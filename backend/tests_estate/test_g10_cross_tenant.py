"""G10: tiap rute estate mendeklarasikan x-authz; walker lintas-tenant."""

from estate import public_api
from helpers import auth, enable, key
from platform_data.testing import contracts, route_walker


async def test_every_estate_route_declares_authz(app):
    assert contracts.authz_violations(route_walker.estate_routes(app, public_api.ROUTE_PREFIXES)) == []


async def test_authz_checker_detects_violation():
    from fastapi import APIRouter, FastAPI

    fake = FastAPI()
    r = APIRouter(prefix="/api/manager/v1")

    @r.get("/x")
    async def x():
        return {}

    @r.get("/y", openapi_extra={"x-authz": "aneh"})
    async def y():
        return {}

    fake.include_router(r)
    v = contracts.authz_violations(route_walker.estate_routes(fake, ("/api/manager/v1",)))
    assert len(v) == 2


async def test_cross_tenant_walker(client, world):
    await enable(world.a)
    await enable(world.b)
    for r in route_walker.estate_routes(client._transport.app, public_api.ROUTE_PREFIXES):
        if r.authz == "public":
            continue
        assert r.authz == "org_owner", f"tambahkan probe walker untuk x-authz={r.authz} ({r.method} {r.path})"
        path_a = route_walker.fill(r.path, {"eid": world.a.estate_id})
        hdr = {"Idempotency-Key": key()}
        resp = await client.request(r.method, path_a, headers={**auth(world.a.staff_token), **hdr})
        assert resp.status_code == 403
        if r.scope == "estate":
            resp = await client.request(r.method, path_a, headers={**auth(world.b.owner_token), **hdr})
            assert resp.status_code == 404, f"{r.method} {r.path} bocor lintas org"
