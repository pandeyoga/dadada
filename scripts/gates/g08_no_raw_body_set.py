"""G8: body mentah tidak boleh masuk ke Mongo. Estate/api = blocking; legacy = ratchet."""

from __future__ import annotations

import ast
from pathlib import Path

from scripts.gates.common import GateResult, Violation, legacy_py, parse, py_files, rel

GATE = "G8"
VERBS = {"get", "post", "put", "patch", "delete"}
DEP_CALLS = {"Depends", "Query", "Header", "Path", "Cookie"}
DUMPS = {"dict", "model_dump"}
WRITES = {
    "insert",
    "patch",
    "insert_one",
    "insert_many",
    "update_one",
    "update_many",
    "replace_one",
    "find_one_and_update",
}


def handlers(tree: ast.Module):
    for n in ast.walk(tree):
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for d in n.decorator_list:
                f = d.func if isinstance(d, ast.Call) else d
                if isinstance(f, ast.Attribute) and f.attr in VERBS and isinstance(f.value, ast.Name):
                    yield n
                    break


def _all_args(fn) -> list[ast.arg]:
    a = fn.args
    return [*a.posonlyargs, *a.args, *a.kwonlyargs]


def _ann_names(ann: ast.expr | None) -> set[str]:
    if ann is None:
        return set()
    return {n.id for n in ast.walk(ann) if isinstance(n, ast.Name)} | {
        n.attr for n in ast.walk(ann) if isinstance(n, ast.Attribute)
    }


def _dump_of(e: ast.expr, params: set[str]) -> bool:
    return (
        isinstance(e, ast.Call)
        and isinstance(e.func, ast.Attribute)
        and e.func.attr in DUMPS
        and isinstance(e.func.value, ast.Name)
        and e.func.value.id in params
    )


def _body_params(fn) -> set[str]:
    """Parameter yang bukan dependensi (Depends/Query/Header/...)."""
    a = fn.args
    pos = [*a.posonlyargs, *a.args]
    defaults = [None] * (len(pos) - len(a.defaults)) + list(a.defaults)
    pairs = list(zip(pos, defaults, strict=False)) + list(zip(a.kwonlyargs, a.kw_defaults, strict=False))
    out = set()
    for arg, d in pairs:
        if isinstance(d, ast.Call) and getattr(d.func, "id", getattr(d.func, "attr", "")) in DEP_CALLS:
            continue
        if arg.arg not in ("self", "request"):
            out.add(arg.arg)
    return out


def new_violations(tree: ast.Module) -> list[tuple[int, str]]:
    out: list[tuple[int, str]] = []
    for fn in handlers(tree):
        params = _body_params(fn)
        for a in _all_args(fn):
            names = _ann_names(a.annotation)
            if names & {"dict", "Dict", "Any"}:
                out.append((a.lineno, f"parameter {a.arg} bertipe dict/Any"))
            if "Request" in names:
                for c in ast.walk(fn):
                    if (
                        isinstance(c, ast.Call)
                        and isinstance(c.func, ast.Attribute)
                        and c.func.attr == "json"
                        and isinstance(c.func.value, ast.Name)
                        and c.func.value.id == a.arg
                    ):
                        out.append((c.lineno, "Request.json() dilarang"))
        for c in ast.walk(fn):
            if isinstance(c, ast.Call) and getattr(c.func, "attr", getattr(c.func, "id", "")) in WRITES:
                for arg in [*c.args, *(k.value for k in c.keywords)]:
                    if _dump_of(arg, params):
                        out.append((arg.lineno, "model_dump()/dict() body diteruskan langsung"))
    return sorted(set(out))


def _tainted(e: ast.expr, params: set[str]) -> bool:
    if isinstance(e, ast.Name):
        return e.id in params
    if _dump_of(e, params):
        return True
    if isinstance(e, ast.Dict):
        return any(k is None and _tainted(v, params) for k, v in zip(e.keys, e.values, strict=False))
    return False


def legacy_count(tree: ast.Module) -> int:
    n = 0
    for fn in handlers(tree):
        params = _body_params(fn)
        for c in ast.walk(fn):
            if isinstance(c, ast.Dict):
                n += sum(
                    1
                    for k, v in zip(c.keys, c.values, strict=False)
                    if isinstance(k, ast.Constant) and k.value == "$set" and _tainted(v, params)
                )
            elif (
                isinstance(c, ast.Call)
                and isinstance(c.func, ast.Attribute)
                and c.func.attr in ("insert_one", "insert_many")
            ):
                n += sum(1 for arg in c.args if _tainted(arg, params))
    return n


def check(root: Path) -> GateResult:
    res = GateResult(GATE)
    for p in py_files(root, "backend/estate/api"):
        for line, msg in new_violations(parse(p)):
            res.blocking.append(Violation(GATE, rel(root, p), line, msg))
    for p in legacy_py(root):
        n = legacy_count(parse(p))
        if n:
            res.ratchet[rel(root, p)] = n
    return res
