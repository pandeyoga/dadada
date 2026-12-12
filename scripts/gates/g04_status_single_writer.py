"""G4: field status hanya ditulis pemiliknya (atau platform_data/transitions.py).

Kode baru (blocking): dict `$set` / argumen `fields` `.patch(` yang memuat status_field sebuah spec,
di luar modul `owner` spec itu. Legacy (ratchet): dict `$set` berkunci status/state/*_status.
"""

from __future__ import annotations

import ast
from collections.abc import Iterator
from pathlib import Path

from scripts.gates import common
from scripts.gates.common import GateResult, Violation, legacy_py, module_name, new_py, parse, rel

GATE = "G4"
TRANSITIONS_FILE = "backend/platform_data/transitions.py"


def _str_keys(d: ast.Dict) -> set[str]:
    return {k.value for k in d.keys if isinstance(k, ast.Constant) and isinstance(k.value, str)}


def _set_dicts(tree: ast.Module) -> Iterator[ast.Dict]:
    for n in ast.walk(tree):
        if isinstance(n, ast.Dict):
            for k, v in zip(n.keys, n.values, strict=False):
                if isinstance(k, ast.Constant) and k.value == "$set" and isinstance(v, ast.Dict):
                    yield v


def _patch_dicts(tree: ast.Module) -> Iterator[ast.Dict]:
    for n in ast.walk(tree):
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "patch":
            args = [n.args[1]] if len(n.args) >= 2 else []
            args += [k.value for k in n.keywords if k.arg == "fields"]
            yield from (a for a in args if isinstance(a, ast.Dict))


def _legacy_status_key(k: str) -> bool:
    return k in ("status", "state") or k.endswith("_status")


def check(root: Path) -> GateResult:
    res = GateResult(GATE)
    specs, errs = common.gate_specs(root, GATE)
    res.blocking += errs
    owners: dict[str, set[str]] = {}
    for s in specs:
        if s.status_field:
            owners.setdefault(s.status_field, set()).add(s.owner)
    for p in new_py(root):
        r = rel(root, p)
        if r == TRANSITIONS_FILE or not owners:
            continue
        mod = module_name(root, p)
        tree = parse(p)
        for d in [*_set_dicts(tree), *_patch_dicts(tree)]:
            for f in sorted(_str_keys(d) & owners.keys()):
                if mod not in owners[f]:
                    who = ", ".join(sorted(owners[f]))
                    res.blocking.append(
                        Violation(GATE, r, d.lineno, f"status `{f}` hanya ditulis {who} atau transitions()")
                    )
    for p in legacy_py(root):
        n = sum(1 for d in _set_dicts(parse(p)) if any(_legacy_status_key(k) for k in _str_keys(d)))
        if n:
            res.ratchet[rel(root, p)] = n
    return res
