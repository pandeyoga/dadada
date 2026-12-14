"""Rute warga di instance tanpa replica set: app-config tetap 200, rute auth 503 bersih (Task 10)."""

from __future__ import annotations

import secrets

BASE = "/api/resident/v1"
DEVICE = {"device_id": "perangkat-sa-0001", "platform": "web", "name": "Peramban SA"}


async def test_resident_routes_without_replica_set(client):
    r = await client.get(f"{BASE}/app-config")
    assert r.status_code == 200, r.text
    assert r.json()["estate_enabled"] is False and r.json()["estate"] is None
    assert r.json()["api_version"] == "v1"

    phone = f"+62857{secrets.randbelow(10**8):08d}"
    body = {"phone": phone, "code": "12345678", "device": DEVICE}
    r = await client.post(f"{BASE}/auth/otp/verify", json=body)
    assert r.status_code == 503, r.text
    assert r.headers["content-type"].startswith("application/problem+json")
    assert r.json()["code"] in ("replica_set_required", "estate_disabled")

    r = await client.post(f"{BASE}/auth/otp/request", json={"phone": phone})
    assert r.status_code == 503 and r.json()["code"] in ("replica_set_required", "estate_disabled")

    client.cookies.clear()
    r = await client.post(f"{BASE}/auth/refresh", headers={"Cookie": "rdg_refresh=d.x"})
    assert r.status_code == 503 and r.json()["code"] in ("replica_set_required", "estate_disabled")
    r = await client.post(f"{BASE}/auth/logout", headers={"Cookie": "rdg_refresh=d.x"})
    assert r.status_code == 204  # logout tidak pernah galat; cookie tetap dihapus

    r = await client.get(f"{BASE}/me/devices", headers={"Authorization": "Bearer bukan.token.sah"})
    assert r.status_code == 401 and r.headers["www-authenticate"] == "Bearer"
    assert (await client.get("/api/health")).status_code == 200
