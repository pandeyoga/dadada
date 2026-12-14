"""Pemeriksa kontrak rute estate: G10 (penanda x-authz/x-money/x-scope) dan G9 (rute uang)."""

from __future__ import annotations

import ast
from collections.abc import Sequence
from pathlib import Path

from platform_data.testing.route_walker import RouteInfo

KNOWN_AUTHZ = frozenset(
    {"public", "org_owner", "estate_admin", "resident", "household_member", "device_cookie"}
)
KNOWN_SCOPES = frozenset({"none", "org", "account", "estate", "household"})
_HOUSEHOLD_SCOPE_PREFIX = "/api/resident/v1/households/{hid}"
_ESTATE_SCOPE_PREFIX = "/api/manager/v1/households/{hid}"


def authz_violations(routes: Sequence[RouteInfo]) -> list[str]:
    out: list[str] = []
    for r in routes:
        if r.authz is None:
            out.append(f"{r.method} {r.path}: x-authz tidak dideklarasikan")
        elif r.authz not in KNOWN_AUTHZ:
            out.append(f"{r.method} {r.path}: x-authz '{r.authz}' tidak dikenal")
    return out


def _path_has(path: str, prefix: str) -> bool:
    return path == prefix or path.startswith(prefix + "/")


def expected_scope(path: str) -> str | None:
    """Scope yang dipaksakan path (None = bebas dipilih): {eid} dan /manager/v1/households/{hid} -> estate."""
    if _path_has(path, _HOUSEHOLD_SCOPE_PREFIX):
        return "household"
    if "{eid}" in path or _path_has(path, _ESTATE_SCOPE_PREFIX):
        return "estate"
    return None


def marker_violations(routes: Sequence[RouteInfo]) -> list[str]:
    out: list[str] = []
    for r in routes:
        where = f"{r.method} {r.path}"
        if r.money is None:
            out.append(f"{where}: x-money tidak dideklarasikan (bool)")
        if r.scope not in KNOWN_SCOPES:
            out.append(f"{where}: x-scope '{r.scope}' tidak dikenal atau tidak dideklarasikan")
            continue
        want = expected_scope(r.path)
        if want is not None and r.scope != want:
            out.append(f"{where}: x-scope harus '{want}' untuk path ini, bukan '{r.scope}'")
    return out


def concurrency_marked_routes(tests_dir: Path) -> set[str]:
    """Rute bertanda `@pytest.mark.concurrency("<route>")` dari AST `test_*.py` (bukan session.items)."""
    marked: set[str] = set()
    for p in sorted(Path(tests_dir).glob("test_*.py")):
        tree = ast.parse(p.read_text(encoding="utf-8"), filename=str(p))
        for n in ast.walk(tree):
            if not (
                isinstance(n, ast.Call)
                and isinstance(n.func, ast.Attribute)
                and n.func.attr == "concurrency"
                and isinstance(n.func.value, ast.Attribute)
                and n.func.value.attr == "mark"
            ):
                continue
            args = list(n.args) + [k.value for k in n.keywords if k.arg == "route"]
            if args and isinstance(args[0], ast.Constant) and isinstance(args[0].value, str):
                marked.add(args[0].value)
    return marked


def money_violations(routes: Sequence[RouteInfo], concurrency_marked: set[str]) -> list[str]:
    out: list[str] = []
    for r in routes:
        if r.money is None:
            out.append(f"{r.method} {r.path}: x-money tidak dideklarasikan (bool)")
            continue
        if not r.money:
            continue
        if not any(getattr(d, "_pd_idempotency", False) for d in r.dependencies):
            out.append(f"{r.method} {r.path}: rute uang tanpa dependensi idempotensi")
        if r.path not in concurrency_marked:
            out.append(f"{r.method} {r.path}: rute uang tanpa uji bertanda concurrency")
    return out
