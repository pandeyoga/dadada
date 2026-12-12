"""G19: adapter estate hanya menyentuh modul dan koleksi yang ada di ALLOWLIST."""

from __future__ import annotations

import ast
from pathlib import Path

from scripts.gates.common import (
    STDLIB,
    THIRD_PARTY_PLATFORM,
    GateResult,
    Violation,
    imports,
    is_pkg_file,
    module_name,
    parse,
    py_files,
    rel,
    top,
)

GATE = "G19"
ADAPTERS = "backend/estate/adapters"


def _allowlist(root: Path) -> tuple[set[str], set[str]]:
    mods: set[str] = set()
    cols: set[str] = set()
    f = Path(root) / ADAPTERS / "ALLOWLIST"
    if f.exists():
        for raw in f.read_text(encoding="utf-8").splitlines():
            parts = raw.split("#", 1)[0].split()
            if len(parts) == 2 and parts[0] == "module":
                mods.add(parts[1])
            elif len(parts) == 2 and parts[0] == "collection":
                cols.add(parts[1])
    return mods, cols


def _collection_uses(tree: ast.Module) -> list[tuple[str | None, int]]:
    out: list[tuple[str | None, int]] = []
    for n in ast.walk(tree):
        if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id == "db":
            if n.attr == "get_collection":
                continue
            out.append((n.attr, n.lineno))
        elif isinstance(n, ast.Subscript) and isinstance(n.value, ast.Name) and n.value.id == "db":
            s = n.slice
            out.append(
                (s.value if isinstance(s, ast.Constant) and isinstance(s.value, str) else None, n.lineno)
            )
        elif (
            isinstance(n, ast.Call)
            and isinstance(n.func, ast.Attribute)
            and n.func.attr == "get_collection"
            and isinstance(n.func.value, ast.Name)
            and n.func.value.id == "db"
        ):
            a = n.args[0] if n.args else None
            out.append(
                (a.value if isinstance(a, ast.Constant) and isinstance(a.value, str) else None, n.lineno)
            )
    return out


def check(root: Path) -> GateResult:
    res = GateResult(GATE)
    mods, cols = _allowlist(root)
    base_ok = STDLIB | THIRD_PARTY_PLATFORM | {"platform_data", "estate"}
    for p in py_files(root, ADAPTERS):
        r = rel(root, p)
        tree = parse(p)
        for m, line in imports(tree, module_name(root, p), is_pkg_file(p)):
            if top(m) in base_ok:
                continue
            if not any(m == a or m.startswith(a + ".") for a in mods):
                res.blocking.append(Violation(GATE, r, line, f"modul {m} tidak ada di ALLOWLIST"))
        for name, line in _collection_uses(tree):
            if name is None:
                res.blocking.append(Violation(GATE, r, line, "nama koleksi dinamis dilarang di adapter"))
            elif name not in cols:
                res.blocking.append(Violation(GATE, r, line, f"koleksi {name} tidak ada di ALLOWLIST"))
    return res
