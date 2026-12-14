"""Probe G10 per label `x-authz`. Tugas yang memperkenalkan label baru menambah satu fungsi probe di `PROBES`.

Probe menerima (client, world, route) dan menegaskan isolasi lintas tenant untuk rute itu.
Param path baru ditambahkan di `fill_values` (nilai dari org A).

Kontrak probe:
- `org_owner`: staf org A tanpa peran owner -> 403. Untuk rute yang path-nya membawa id milik org A
  (scope `estate` atau `org`), owner org B -> 404 (bukan 403, bukan 2xx).
- `estate_admin`: staf org A tanpa penugasan kawasan -> 403; owner org B dengan id org A -> 404.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from helpers import auth, key
from platform_data.testing.route_walker import RouteInfo, fill

Probe = Callable[[Any, Any, RouteInfo], Awaitable[None]]


def fill_values(world: Any) -> dict[str, str]:
    """Nilai param path dari dunia uji (org A). Param tak dikenal -> KeyError di `route_walker.fill`."""
    return {
        "eid": world.a.estate_id,
        "sid": world.a.scope_id,
        "oid": world.a.operator_id,
        "hid": world.a.household_ids[0],
        "batch_id": "batch-uji-tidak-ada",  # 403/404 jatuh sebelum rute mencari batch
    }


def _carries_org_a_id(r: RouteInfo) -> bool:
    return r.scope in ("estate", "org", "household") and "{" in r.path


async def _call(client: Any, r: RouteInfo, path: str, token: str) -> Any:
    headers = {**auth(token), "Idempotency-Key": key()}
    return await client.request(r.method, path, headers=headers)


async def probe_org_owner(client: Any, world: Any, r: RouteInfo) -> None:
    path_a = fill(r.path, fill_values(world))
    resp = await _call(client, r, path_a, world.a.staff_token)
    assert resp.status_code == 403, f"{r.method} {r.path}: staf non-owner harus 403"
    if _carries_org_a_id(r):
        resp = await _call(client, r, path_a, world.b.owner_token)
        assert resp.status_code == 404, f"{r.method} {r.path} bocor lintas org: {resp.status_code}"


async def probe_estate_admin(client: Any, world: Any, r: RouteInfo) -> None:
    path_a = fill(r.path, fill_values(world))
    resp = await _call(client, r, path_a, world.a.staff_token)
    assert resp.status_code == 403, f"{r.method} {r.path}: staf tanpa penugasan kawasan harus 403"
    resp = await _call(client, r, path_a, world.b.owner_token)
    assert resp.status_code == 404, f"{r.method} {r.path} bocor lintas org: {resp.status_code}"


PROBES: dict[str, Probe] = {"org_owner": probe_org_owner, "estate_admin": probe_estate_admin}
