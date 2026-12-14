"""Probe G10 per label `x-authz`. Tugas yang memperkenalkan label baru menambah satu fungsi probe di `PROBES`.

Probe menerima (client, world, route) dan menegaskan isolasi lintas tenant untuk rute itu.
Param path baru ditambahkan di `fill_values`.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from helpers import auth, key
from platform_data.testing.route_walker import RouteInfo, fill

Probe = Callable[[Any, Any, RouteInfo], Awaitable[None]]


def fill_values(world: Any) -> dict[str, str]:
    """Nilai param path dari dunia uji (org A). Param tak dikenal -> KeyError di `route_walker.fill`."""
    return {"eid": world.a.estate_id}


async def probe_org_owner(client: Any, world: Any, r: RouteInfo) -> None:
    path_a = fill(r.path, fill_values(world))
    hdr = {"Idempotency-Key": key()}
    resp = await client.request(r.method, path_a, headers={**auth(world.a.staff_token), **hdr})
    assert resp.status_code == 403, f"{r.method} {r.path}: staf non-owner harus 403"
    if r.scope == "estate":
        resp = await client.request(r.method, path_a, headers={**auth(world.b.owner_token), **hdr})
        assert resp.status_code == 404, f"{r.method} {r.path} bocor lintas org"


PROBES: dict[str, Probe] = {"org_owner": probe_org_owner}
