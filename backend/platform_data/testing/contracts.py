"""Pemeriksa kontrak rute estate: G10 (x-authz dikenal) dan G9 (rute uang: idempotensi + concurrency)."""

from __future__ import annotations

from collections.abc import Sequence

from platform_data.testing.route_walker import RouteInfo

KNOWN_AUTHZ = frozenset({"public", "org_owner"})  # F2 menambah household_member, estate_staff, on_duty


def authz_violations(routes: Sequence[RouteInfo]) -> list[str]:
    out: list[str] = []
    for r in routes:
        if r.authz is None:
            out.append(f"{r.method} {r.path}: x-authz tidak dideklarasikan")
        elif r.authz not in KNOWN_AUTHZ:
            out.append(f"{r.method} {r.path}: x-authz '{r.authz}' tidak dikenal")
    return out


def money_violations(routes: Sequence[RouteInfo], concurrency_marked: set[str]) -> list[str]:
    out: list[str] = []
    for r in routes:
        if not r.money:
            continue
        if not any(getattr(d, "_pd_idempotency", False) for d in r.dependencies):
            out.append(f"{r.method} {r.path}: rute uang tanpa dependensi idempotensi")
        if r.path not in concurrency_marked:
            out.append(f"{r.method} {r.path}: rute uang tanpa uji bertanda concurrency")
    return out
