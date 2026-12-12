"""G1: router tidak menyentuh db. Legacy = ratchet; estate/api = blocking."""

from __future__ import annotations

import ast
from pathlib import Path

from scripts.gates.common import (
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

GATE = "G1"
DB_TOPS = {"db", "pymongo"}
NEW_FORBIDDEN = ("platform_data.collections", "platform_data.repo")


def _is_db_top(name: str) -> bool:
    return top(name) in DB_TOPS or top(name).startswith("motor")


def _db_uses(tree: ast.Module) -> list[int]:
    return [
        n.lineno
        for n in ast.walk(tree)
        if isinstance(n, (ast.Attribute, ast.Subscript))
        and isinstance(n.value, ast.Name)
        and n.value.id == "db"
    ]


def check(root: Path) -> GateResult:
    res = GateResult(GATE)
    for p in py_files(root, "backend/routers"):
        tree = parse(p)
        n = sum(1 for m, _ in imports(tree, module_name(root, p), is_pkg_file(p)) if _is_db_top(m))
        n += len(_db_uses(tree))
        if n:
            res.ratchet[rel(root, p)] = n
    for p in py_files(root, "backend/estate/api"):
        tree = parse(p)
        r = rel(root, p)
        for m, line in imports(tree, module_name(root, p), is_pkg_file(p)):
            if _is_db_top(m) or any(m == f or m.startswith(f + ".") for f in NEW_FORBIDDEN):
                res.blocking.append(Violation(GATE, r, line, f"router estate dilarang mengimpor {m}"))
        for line in _db_uses(tree):
            res.blocking.append(Violation(GATE, r, line, "router estate dilarang memakai db"))
    return res
