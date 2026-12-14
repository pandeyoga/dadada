"""G9: rute uang wajib dependensi idempotensi dan uji concurrency."""

from pathlib import Path

from estate import public_api
from fastapi import APIRouter, Depends, FastAPI
from platform_data.testing import contracts, route_walker


def test_money_routes_have_idempotency_and_concurrency(app):
    marked = contracts.concurrency_marked_routes(Path(__file__).parent)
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
    assert len(v) == 2 and all("/api/manager/v1/pay" in x for x in v)


def _idem_dep():
    return None


_idem_dep._pd_idempotency = True


def _money_violations(*, idem: bool, marked: bool) -> list[str]:
    fake = FastAPI()
    r = APIRouter(prefix="/api/manager/v1")
    deps = [Depends(_idem_dep)] if idem else []

    @r.post("/pay", dependencies=deps, openapi_extra={"x-authz": "org_owner", "x-money": True})
    async def pay():
        return {}

    fake.include_router(r)
    routes = route_walker.estate_routes(fake, ("/api/manager/v1",))
    return contracts.money_violations(routes, {"/api/manager/v1/pay"} if marked else set())


def test_money_checker_each_condition_alone():
    only_missing_mark = _money_violations(idem=True, marked=False)
    assert len(only_missing_mark) == 1 and "concurrency" in only_missing_mark[0]
    only_missing_idem = _money_violations(idem=False, marked=True)
    assert len(only_missing_idem) == 1 and "idempotensi" in only_missing_idem[0]
    assert _money_violations(idem=True, marked=True) == []
    assert len(_money_violations(idem=False, marked=False)) == 2


def test_concurrency_marks_collected_from_ast(tmp_path):
    (tmp_path / "test_a.py").write_text(
        "import pytest\n"
        "pytestmark = pytest.mark.concurrency('/p/pay')\n"
        "@pytest.mark.concurrency('/p/other')\n"
        "async def test_x(): ...\n"
        "class TestK:\n"
        "    @pytest.mark.concurrency(route='/p/kw')\n"
        "    def test_y(self): ...\n"
        "@pytest.mark.skip\n"
        "def test_z(): ...\n",
        encoding="utf-8",
    )
    (tmp_path / "other.py").write_text("import pytest\n@pytest.mark.concurrency('/no')\ndef t(): ...\n")
    assert contracts.concurrency_marked_routes(tmp_path) == {"/p/pay", "/p/other", "/p/kw"}


def test_money_none_is_violation():
    fake = FastAPI()
    r = APIRouter(prefix="/api/manager/v1")

    @r.get("/q", openapi_extra={"x-authz": "org_owner"})
    async def q():
        return {}

    fake.include_router(r)
    v = contracts.money_violations(route_walker.estate_routes(fake, ("/api/manager/v1",)), set())
    assert len(v) == 1 and "x-money" in v[0]
