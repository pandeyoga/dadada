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
    money: bool
    scope: str | None
    dependencies: tuple[Callable, ...]


def _calls(dependant: Any) -> list[Callable]:
    out: list[Callable] = []
    for d in dependant.dependencies:
        if d.call is not None:
            out.append(d.call)
        out.extend(_calls(d))
    return out


def estate_routes(app: FastAPI, prefixes: Sequence[str]) -> list[RouteInfo]:
    found: list[RouteInfo] = []
    for r in app.routes:
        if not isinstance(r, APIRoute) or not any(r.path.startswith(p) for p in prefixes):
            continue
        extra = r.openapi_extra or {}
        deps = tuple(_calls(r.dependant))
        for method in sorted(r.methods - {"HEAD", "OPTIONS"}):
            found.append(
                RouteInfo(
                    method=method,
                    path=r.path,
                    authz=extra.get("x-authz"),
                    money=bool(extra.get("x-money", False)),
                    scope=extra.get("x-scope"),
                    dependencies=deps,
                )
            )
    return found


def fill(path: str, values: Mapping[str, str]) -> str:
    def sub(m: re.Match) -> str:
        return values[m.group(1)]

    return re.sub(r"\{([A-Za-z_][A-Za-z0-9_]*)(?::[^}]*)?\}", sub, path)
