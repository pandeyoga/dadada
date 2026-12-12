"""G11: higiene waktu (tanpa utcnow/today/now naif) dan uang (tanpa round/float di jalur uang)."""

from __future__ import annotations

import ast
from pathlib import Path

from scripts.gates.common import (
    GateResult,
    Violation,
    import_aliases,
    legacy_py,
    new_py,
    parse,
    rel,
    resolve_dotted,
)

GATE = "G11"
MONEY_PATHS = (
    "backend/estate/billing/",
    "backend/estate/payments/",
    "backend/estate/ledger/",
    "backend/platform_data/money.py",
)


def _is_dt(v: ast.expr, aliases: dict[str, str]) -> bool:
    d = resolve_dotted(v, aliases)
    return d in ("datetime.datetime", "datetime.date") or (
        isinstance(v, ast.Name) and v.id in ("date", "datetime") and v.id not in aliases
    )


def _naive_now(n: ast.Call) -> bool:
    if not n.args and not n.keywords:
        return True
    is_none = lambda e: isinstance(e, ast.Constant) and e.value is None  # noqa: E731
    if len(n.args) == 1 and not n.keywords:
        return is_none(n.args[0])
    return not n.args and len(n.keywords) == 1 and n.keywords[0].arg == "tz" and is_none(n.keywords[0].value)


def _is_dt_literal(v: ast.expr) -> bool:
    if isinstance(v, ast.Name):
        return v.id in ("date", "datetime")
    return isinstance(v, ast.Attribute) and v.attr in ("date", "datetime")


def time_uses(tree: ast.Module, legacy: bool = False) -> list[int]:
    """legacy=True memakai pencocok sempit (nama literal, tanpa alias/None-tz) demi baseline ratchet."""
    aliases = import_aliases(tree)
    is_dt = (lambda v, _a: _is_dt_literal(v)) if legacy else _is_dt
    now_ok = (lambda n: not n.args and not n.keywords) if legacy else _naive_now
    out: list[int] = []
    for n in ast.walk(tree):
        if not (isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)):
            continue
        f = n.func
        if f.attr in ("utcnow", "utcfromtimestamp"):
            out.append(n.lineno)
        elif f.attr == "today" and is_dt(f.value, aliases):
            out.append(n.lineno)
        elif f.attr == "now" and now_ok(n) and is_dt(f.value, aliases):
            out.append(n.lineno)
    return out


def money_uses(tree: ast.Module) -> list[tuple[int, str]]:
    out: list[tuple[int, str]] = []
    for n in ast.walk(tree):
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "round":
            out.append((n.lineno, "round() dilarang di jalur uang; pakai money.*"))
        elif isinstance(n, ast.ClassDef):
            for s in n.body:
                if isinstance(s, ast.AnnAssign) and any(
                    isinstance(x, ast.Name) and x.id == "float" for x in ast.walk(s.annotation)
                ):
                    out.append((s.lineno, "anotasi float dilarang di jalur uang; pakai int rupiah"))
    return out


def check(root: Path) -> GateResult:
    res = GateResult(GATE)
    for p in new_py(root):
        r = rel(root, p)
        tree = parse(p)
        for line in time_uses(tree):
            res.blocking.append(Violation(GATE, r, line, "waktu naif dilarang; pakai bizdate.now_utc()"))
        if any(r.startswith(m) for m in MONEY_PATHS):
            for line, msg in money_uses(tree):
                res.blocking.append(Violation(GATE, r, line, msg))
    for p in legacy_py(root):
        n = len(time_uses(parse(p), legacy=True))
        if n:
            res.ratchet[rel(root, p)] = n
    return res
