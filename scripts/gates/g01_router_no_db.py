"""G1: router tidak menyentuh db. Legacy = ratchet; estate/api = blocking."""

from __future__ import annotations

import ast
from pathlib import Path

from scripts.gates.common import (
    GateResult,
    Violation,
    import_aliases,
    imports,
    is_pkg_file,
    module_name,
    parse,
    py_files,
    rel,
    resolve_dotted,
    top,
)

GATE = "G1"
DB_TOPS = {"db", "pymongo", "bson"}
NEW_FORBIDDEN = ("platform_data.collections", "platform_data.repo")
DYNAMIC_IMPORTERS = {"importlib.import_module", "importlib.__import__", "__import__"}
DB_NAMES = {"db", "db.db"}  # modul `db` atau objek `db.db` (alias dipulihkan)


def _is_db_top(name: str) -> bool:
    return top(name) in DB_TOPS or top(name).startswith("motor")


def _is_forbidden(name: str) -> bool:
    return _is_db_top(name) or any(name == f or name.startswith(f + ".") for f in NEW_FORBIDDEN)


def _dynamic_import_hits(tree: ast.Module, aliases: dict[str, str]) -> list[tuple[int, str]]:
    out: list[tuple[int, str]] = []
    for n in ast.walk(tree):
        if not isinstance(n, ast.Call):
            continue
        fn = resolve_dotted(n.func, aliases)
        if fn not in DYNAMIC_IMPORTERS:
            continue
        arg = n.args[0] if n.args else next((k.value for k in n.keywords if k.arg == "name"), None)
        if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
            if _is_forbidden(arg.value):
                out.append((n.lineno, f"impor dinamis {arg.value}"))
        else:
            out.append((n.lineno, "impor dinamis dengan argumen non-literal"))
    return out


def _attribute_hits(tree: ast.Module, aliases: dict[str, str]) -> list[tuple[int, str]]:
    """`pd.repo.x` (alias/paket) ke modul terlarang; hanya rantai terluar (tanpa hitung ganda)."""
    inner = {id(n.value) for n in ast.walk(tree) if isinstance(n, ast.Attribute)}
    out: list[tuple[int, str]] = []
    for n in ast.walk(tree):
        if isinstance(n, ast.Attribute) and id(n) not in inner:
            full = resolve_dotted(n, aliases)
            if full and any(full == f or full.startswith(f + ".") for f in NEW_FORBIDDEN):
                out.append((n.lineno, f"akses atribut {full}"))
    return out


def _db_uses(tree: ast.Module, aliases: dict[str, str]) -> list[tuple[int, str]]:
    out: list[tuple[int, str]] = []
    for n in ast.walk(tree):
        if isinstance(n, (ast.Attribute, ast.Subscript)) and isinstance(n.value, ast.Name):
            if aliases.get(n.value.id, n.value.id) in DB_NAMES:
                out.append((n.lineno, "pemakaian db"))
    return out


def _hits(root: Path, p: Path) -> list[tuple[int, str]]:
    tree = parse(p)
    aliases = import_aliases(tree)
    out = [
        (line, f"impor {m}")
        for m, line in imports(tree, module_name(root, p), is_pkg_file(p))
        if _is_forbidden(m)
    ]
    out += _attribute_hits(tree, aliases) + _db_uses(tree, aliases) + _dynamic_import_hits(tree, aliases)
    return sorted(out)


def check(root: Path) -> GateResult:
    res = GateResult(GATE)
    for p in py_files(root, "backend/routers"):
        # legacy: hanya impor db/pymongo/motor/bson (bukan platform_data) + pemakaian db + impor dinamis
        tree = parse(p)
        aliases = import_aliases(tree)
        n = sum(1 for m, _ in imports(tree, module_name(root, p), is_pkg_file(p)) if _is_db_top(m))
        n += len(_db_uses(tree, aliases))
        n += sum(1 for _ in _dynamic_import_hits(tree, aliases))
        if n:
            res.ratchet[rel(root, p)] = n
    for p in py_files(root, "backend/estate/api"):
        r = rel(root, p)
        for line, what in _hits(root, p):
            res.blocking.append(Violation(GATE, r, line, f"router estate dilarang: {what}"))
    return res
