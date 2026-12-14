"""G10: tiap rute estate mendeklarasikan x-authz, x-money, x-scope; walker lintas-tenant per probe x-authz."""

import g10_probes
from estate import public_api
from fastapi import APIRouter, FastAPI
from platform_data.testing import contracts, route_walker


def _routes(app):
    return route_walker.estate_routes(app, public_api.ROUTE_PREFIXES)


async def test_every_estate_route_declares_authz(app):
    assert contracts.authz_violations(_routes(app)) == []


async def test_every_estate_route_declares_markers(app):
    assert contracts.marker_violations(_routes(app)) == []


async def test_authz_checker_detects_violation():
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


async def test_marker_checker_detects_missing_and_wrong():
    fake = FastAPI()
    r = APIRouter(prefix="/api/manager/v1")

    @r.get("/a", openapi_extra={"x-authz": "public", "x-scope": "none"})  # tanpa x-money
    async def a():
        return {}

    @r.get("/b", openapi_extra={"x-authz": "public", "x-money": False, "x-scope": "aneh"})
    async def b():
        return {}

    @r.get("/e/{eid}", openapi_extra={"x-authz": "public", "x-money": False, "x-scope": "none"})
    async def e(eid: str):
        return {}

    fake.include_router(r)
    v = contracts.marker_violations(route_walker.estate_routes(fake, ("/api/manager/v1",)))
    assert len(v) == 3
    assert any("/a" in x and "x-money" in x for x in v)
    assert any("/b" in x and "x-scope" in x for x in v)
    assert any("/e/{eid}" in x and "estate" in x for x in v)


async def test_marker_checker_household_prefixes():
    fake = FastAPI()
    r1 = APIRouter(prefix="/api/resident/v1")
    r2 = APIRouter(prefix="/api/manager/v1")

    @r1.get("/households/{hid}/x", openapi_extra={"x-authz": "public", "x-money": False, "x-scope": "estate"})
    async def a(hid: str):
        return {}

    @r2.get(
        "/households/{hid}",
        openapi_extra={"x-authz": "public", "x-money": False, "x-scope": "household"},
    )
    async def b(hid: str):
        return {}

    fake.include_router(r1)
    fake.include_router(r2)
    v = contracts.marker_violations(
        route_walker.estate_routes(fake, ("/api/manager/v1", "/api/resident/v1"))
    )
    assert len(v) == 2


def test_prefix_requires_segment_boundary():
    fake = FastAPI()

    @fake.get("/api/estatex/y", openapi_extra={"x-authz": "public"})
    async def y():
        return {}

    @fake.get("/api/estate/z", openapi_extra={"x-authz": "public"})
    async def z():
        return {}

    paths = [r.path for r in route_walker.estate_routes(fake, ("/api/estate",))]
    assert paths == ["/api/estate/z"]


def test_foreign_routes_detected():
    from starlette.routing import Route

    fake = FastAPI()
    fake.router.routes.append(Route("/api/estate/raw", lambda request: None))
    fake.router.routes.append(Route("/api/estatex/raw", lambda request: None))
    assert route_walker.foreign_routes(fake, ("/api/estate",)) == ["/api/estate/raw"]


async def test_no_foreign_routes_under_estate_prefixes(app):
    assert route_walker.foreign_routes(app, public_api.ROUTE_PREFIXES) == []


async def test_every_authz_label_has_probe(app):
    labels = {r.authz for r in _routes(app) if r.authz != "public"}
    missing = labels - set(g10_probes.PROBES)
    assert not missing, f"tambahkan probe di g10_probes.PROBES untuk x-authz={sorted(missing)}"
    assert set(g10_probes.PROBES) <= contracts.KNOWN_AUTHZ


def test_fill_values_unknown_param_message():
    import pytest

    with pytest.raises(KeyError, match="tambahkan nilai zzz di g10_probes.fill_values"):
        route_walker.fill("/x/{zzz}", {})


async def test_cross_tenant_walker(client, world):
    from helpers import enable

    await enable(world.a)
    await enable(world.b)
    for r in route_walker.estate_routes(client._transport.app, public_api.ROUTE_PREFIXES):
        if r.authz == "public":
            continue
        probe = g10_probes.PROBES.get(r.authz)
        assert probe is not None, f"tambahkan probe G10 untuk x-authz={r.authz} ({r.method} {r.path})"
        await probe(client, world, r)
