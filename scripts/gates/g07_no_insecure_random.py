"""G7: modul random dilarang. Kode baru = blocking; legacy = ratchet."""

from __future__ import annotations

import ast
from pathlib import Path

from scripts.gates.common import GateResult, Violation, legacy_py, new_py, parse, rel

GATE = "G7"


def uses(tree: ast.Module) -> list[int]:
    out: list[int] = []
    for n in ast.walk(tree):
        if isinstance(n, ast.Import) and any(a.name.split(".")[0] == "random" for a in n.names):
            out.append(n.lineno)
        elif isinstance(n, ast.ImportFrom) and not n.level and (n.module or "").split(".")[0] == "random":
            out.append(n.lineno)
    return out


def check(root: Path) -> GateResult:
    res = GateResult(GATE)
    for p in new_py(root):
        for line in uses(parse(p)):
            res.blocking.append(Violation(GATE, rel(root, p), line, "modul random dilarang; pakai secrets"))
    for p in legacy_py(root):
        n = len(uses(parse(p)))
        if n:
            res.ratchet[rel(root, p)] = n
    return res
