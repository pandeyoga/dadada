"""Probe G10 per label `x-authz`. Tugas yang memperkenalkan label baru menambah satu fungsi probe di `PROBES`.

Probe menerima (client, world, route) dan menegaskan isolasi lintas tenant untuk rute itu.
Param path baru ditambahkan di `fill_values` (nilai dari org A).

Kontrak probe:
- `org_owner`: staf org A tanpa peran owner -> 403. Untuk rute yang path-nya membawa id milik org A
  (scope `estate` atau `org`), owner org B -> 404 (bukan 403, bukan 2xx).
- `estate_admin`: staf org A tanpa penugasan kawasan -> 403; owner org B dengan id org A -> 404.
- `resident`: tanpa token -> 401 (`WWW-Authenticate: Bearer`). Untuk rute yang path-nya membawa id
  (mis. `{did}` perangkat warga org A), token warga org B -> 404.
- `device_cookie`: tanpa cookie `rdg_refresh` (klien tanpa jar cookie) -> 401.
- `household_member`: tanpa token -> 401; pemilik rumah tangga 2 org A pada `hid` rumah tangga 1 -> 404;
  warga org B -> 404 (rumah tangga lain dan org lain tidak dibedakan, bukan 403).
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

import httpx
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
        "did": world.a.residents[0].device_doc_id,  # perangkat warga org A
        "mid": world.a.residents[0].member_id,  # anggota pemilik rumah tangga 1 org A
        "iid": world.a.residents[0].member_id,  # undangan (sudah diterima) pemilik rumah tangga 1 org A
        "nid": world.a.residents[0].notification_id,  # notifikasi warga org A (undangan pemilik BAST)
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


async def probe_resident(client: Any, world: Any, r: RouteInfo) -> None:
    path_a = fill(r.path, fill_values(world))
    resp = await client.request(r.method, path_a, headers={"Idempotency-Key": key()})
    assert resp.status_code == 401, f"{r.method} {r.path}: tanpa token warga harus 401"
    assert resp.headers.get("www-authenticate") == "Bearer", f"{r.method} {r.path}: WWW-Authenticate"
    if "{" in r.path:
        resp = await _call(client, r, path_a, world.b.residents[0].token)
        assert resp.status_code == 404, f"{r.method} {r.path} bocor lintas org: {resp.status_code}"


async def probe_household_member(client: Any, world: Any, r: RouteInfo) -> None:
    path_a = fill(r.path, fill_values(world))
    resp = await client.request(r.method, path_a, headers={"Idempotency-Key": key()})
    assert resp.status_code == 401, f"{r.method} {r.path}: tanpa token warga harus 401"
    other_home = world.a.residents[1]
    assert other_home.household_id != world.a.household_ids[0]
    resp = await _call(client, r, path_a, other_home.token)
    assert resp.status_code == 404, f"{r.method} {r.path} bocor ke rumah tangga lain: {resp.status_code}"
    resp = await _call(client, r, path_a, world.b.residents[0].token)
    assert resp.status_code == 404, f"{r.method} {r.path} bocor lintas org: {resp.status_code}"


async def probe_device_cookie(client: Any, world: Any, r: RouteInfo) -> None:
    path_a = fill(r.path, fill_values(world))
    async with httpx.AsyncClient(transport=client._transport, base_url=str(client.base_url)) as bare:
        resp = await bare.request(r.method, path_a)
    assert resp.status_code == 401, f"{r.method} {r.path}: tanpa cookie perangkat harus 401"


PROBES: dict[str, Probe] = {
    "org_owner": probe_org_owner,
    "estate_admin": probe_estate_admin,
    "resident": probe_resident,
    "device_cookie": probe_device_cookie,
    "household_member": probe_household_member,
}
