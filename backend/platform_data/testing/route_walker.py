"""Penjelajah rute estate untuk G9/G10: metadata `x-*` dan dependensi tiap rute (bebas legacy)."""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from fastapi import FastAPI
from fastapi.routing import APIRoute


@dataclass(frozen=True)
class RouteInfo:
    method: str
    path: str
    authz: str | None
    money: bool | None  # None = x-money tidak dideklarasikan sebagai bool
    scope: str | None
    dependencies: tuple[Callable, ...]


def _calls(dependant: Any) -> list[Callable]:
    out: list[Callable] = []
    for d in dependant.dependencies:
        if d.call is not None:
            out.append(d.call)
        out.extend(_calls(d))
    return out


def under_prefix(path: str, prefixes: Sequence[str]) -> bool:
    """Awalan cocok di batas segmen: `/api/estatex/y` tidak ikut `/api/estate`."""
    return any(path == p or path.startswith(p + "/") for p in prefixes)


def foreign_routes(app: FastAPI, prefixes: Sequence[str]) -> list[str]:
    """Rute non-`APIRoute` (Route/Mount mentah) di bawah awalan estate: tidak punya penanda `x-*`."""
    return [
        r.path
        for r in app.routes
        if not isinstance(r, APIRoute) and under_prefix(getattr(r, "path", "") or "", prefixes)
    ]


def estate_routes(app: FastAPI, prefixes: Sequence[str]) -> list[RouteInfo]:
    found: list[RouteInfo] = []
    for r in app.routes:
        if not isinstance(r, APIRoute) or not under_prefix(r.path, prefixes):
            continue
        extra = r.openapi_extra or {}
        money = extra.get("x-money")
        deps = tuple(_calls(r.dependant))
        for method in sorted(r.methods - {"HEAD", "OPTIONS"}):
            found.append(
                RouteInfo(
                    method=method,
                    path=r.path,
                    authz=extra.get("x-authz"),
                    money=money if isinstance(money, bool) else None,
                    scope=extra.get("x-scope"),
                    dependencies=deps,
                )
            )
    return found


def fill(path: str, values: Mapping[str, str]) -> str:
    def sub(m: re.Match) -> str:
        name = m.group(1)
        if name not in values:
            raise KeyError(f"tambahkan nilai {name} di g10_probes.fill_values")
        return values[name]

    return re.sub(r"\{([A-Za-z_][A-Za-z0-9_]*)(?::[^}]*)?\}", sub, path)
