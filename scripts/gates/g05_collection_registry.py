"""G5: koleksi hanya lewat registry.

Kode baru (blocking): `database()[...]`/`db[...]` dan `raw("<literal>")` di luar collections.py;
`CollectionSpec(` di luar modul spec terdaftar (`common.spec_modules`). Tiap spec terdaftar wajib
punya indeks unik bisnis dan berkas kartu desain yang ada (kecuali "-").
"""

from __future__ import annotations

import ast
from pathlib import Path

from scripts.gates import common
from scripts.gates.common import GateResult, Violation, module_name, new_py, parse, rel

GATE = "G5"
COLLECTIONS_FILE = "backend/platform_data/collections.py"
# Harness uji membuat spec sementara (probe_spec/temp_spec), tidak pernah lewat registry.
TESTING_DIR = "backend/platform_data/testing/"


def _callee(f: ast.expr) -> str | None:
    if isinstance(f, ast.Name):
        return f.id
    if isinstance(f, ast.Attribute):
        return f.attr
    return None


def _raw_access(tree: ast.Module) -> list[tuple[int, str]]:
    out: list[tuple[int, str]] = []
    for n in ast.walk(tree):
        if isinstance(n, ast.Subscript):
            v = n.value
            if isinstance(v, ast.Name) and v.id == "db":
                out.append((n.lineno, "db[...] dilarang; pakai collections.raw(spec) / repo"))
            elif isinstance(v, ast.Call) and _callee(v.func) == "database":
                out.append((n.lineno, "database()[...] dilarang; pakai collections.raw(spec) / repo"))
        elif (
            isinstance(n, ast.Call)
            and _callee(n.func) == "raw"
            and n.args
            and isinstance(n.args[0], ast.Constant)
            and isinstance(n.args[0].value, str)
        ):
            out.append((n.lineno, "raw('<nama>') dilarang; raw() menerima CollectionSpec terdaftar"))
    return out


def _spec_calls(tree: ast.Module) -> list[int]:
    return [
        n.lineno for n in ast.walk(tree) if isinstance(n, ast.Call) and _callee(n.func) == "CollectionSpec"
    ]


def check(root: Path) -> GateResult:
    res = GateResult(GATE)
    registered = common.spec_modules(root)
    for p in new_py(root):
        r = rel(root, p)
        tree = parse(p)
        if r != COLLECTIONS_FILE:
            for line, msg in _raw_access(tree):
                res.blocking.append(Violation(GATE, r, line, msg))
        if module_name(root, p) not in registered and not r.startswith(TESTING_DIR):
            for line in _spec_calls(tree):
                res.blocking.append(
                    Violation(GATE, r, line, "CollectionSpec( hanya di modul SPEC_MODULES terdaftar")
                )
    specs, errs = common.gate_specs(root, GATE)
    res.blocking += errs
    for s in specs:
        card = s.design_card
        where = card if card != "-" else common.REGISTRY_FILE
        if not any(ix.unique and ix.business_key for ix in s.indexes):
            res.blocking.append(Violation(GATE, where, 1, f"spec `{s.name}` tanpa indeks unik bisnis"))
        if card != "-" and not (Path(root) / card).is_file():
            res.blocking.append(Violation(GATE, card, 1, f"spec `{s.name}`: berkas kartu desain tidak ada"))
    return res
