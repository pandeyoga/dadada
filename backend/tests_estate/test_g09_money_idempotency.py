"""G9: rute uang wajib dependensi idempotensi dan uji concurrency."""

from estate import public_api
from fastapi import APIRouter, FastAPI
from platform_data.testing import contracts, route_walker


def test_money_routes_have_idempotency_and_concurrency(app, request):
    marked = {m.args[0] for it in request.session.items for m in it.iter_markers("concurrency")}
    assert (
        contracts.money_violations(route_walker.estate_routes(app, public_api.ROUTE_PREFIXES), marked) == []
    )


def test_money_checker_detects_violation():
    fake = FastAPI()
    r = APIRouter(prefix="/api/manager/v1")

    @r.post("/pay", openapi_extra={"x-authz": "org_owner", "x-money": True})
    async def pay():
        return {}

    fake.include_router(r)
    v = contracts.money_violations(route_walker.estate_routes(fake, ("/api/manager/v1",)), set())
    assert len(v) >= 1 and all("/api/manager/v1/pay" in x for x in v)
