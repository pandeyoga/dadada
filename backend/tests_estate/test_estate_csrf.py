"""CSRF (ADR 0014): rute tulis estate menolak permintaan peramban dari situs lain lewat cek Origin/Referer."""

import httpx
import pytest
import pytest_asyncio
from estate import public_api
from estate.api.deps import require_same_origin
from helpers import auth, enable, key
from platform_data import errors, flags
from starlette.requests import Request

DISABLE = "/api/manager/v1/instance/estate-disable"
# Rute cookie warga (tanpa Bearer, hanya cookie `rdg_refresh`): wajib ikut dijalani walker CSRF.
COOKIE_ROUTES = (("POST", "/api/resident/v1/auth/refresh"), ("POST", "/api/resident/v1/auth/logout"))
UNSAFE = {"POST", "PUT", "PATCH", "DELETE"}
EVIL = "https://situs-jahat.example"


def _estate_write_routes(app) -> list[tuple[str, str]]:
    out = []
    for r in app.routes:
        path = getattr(r, "path", "")
        if any(path.startswith(p) for p in public_api.ROUTE_PREFIXES):
            out += [(m, path) for m in sorted((getattr(r, "methods", None) or set()) & UNSAFE)]
    return out


@pytest_asyncio.fixture
async def browser(app, world):
    """Klien dengan sesi cookie owner org B, seperti peramban korban."""
    transport = httpx.ASGITransport(app=app)
    cookies = {"access_token": world.b.owner_token}
    async with httpx.AsyncClient(transport=transport, base_url="http://test", cookies=cookies) as c:
        yield c
    await enable(world.b)


def _rejected(r) -> bool:
    return (
        r.status_code == 403
        and r.headers["content-type"].startswith("application/problem+json")
        and r.json()["code"] == "cross_origin_rejected"
    )


async def test_every_estate_write_route_rejects_foreign_origin(app, browser, world):
    routes = _estate_write_routes(app)
    assert ("POST", DISABLE) in routes
    assert set(COOKIE_ROUTES) <= set(routes), "walker kehilangan rute cookie warga (ROUTE_PREFIXES?)"
    for method, path in routes:
        url = path.replace("{eid}", world.b.estate_id)
        r = await browser.request(method, url, headers={"Origin": EVIL, "Idempotency-Key": key()})
        assert _rejected(r), (method, path, r.status_code, r.text)


async def test_foreign_form_post_cannot_disable_estate(browser, world):
    await enable(world.b)
    r = await browser.post(DISABLE, data={"x": "1"}, headers={"Origin": EVIL})
    assert _rejected(r)
    assert await flags.is_enabled(world.b.org_id)


async def test_foreign_bearer_request_is_also_rejected(client, world):
    await enable(world.b)
    r = await client.post(DISABLE, headers={**auth(world.b.owner_token), "Origin": EVIL})
    assert _rejected(r)
    assert await flags.is_enabled(world.b.org_id)


async def test_null_origin_rejected(browser, world):
    assert _rejected(await browser.post(DISABLE, headers={"Origin": "null"}))


async def test_referer_used_when_origin_missing(browser, world):
    assert _rejected(await browser.post(DISABLE, headers={"Referer": f"{EVIL}/halaman"}))
    assert _rejected(await browser.post(DISABLE, headers={"Referer": "bukan-url"}))
    r = await browser.post(DISABLE, headers={"Referer": "http://test/app/kawasan"})
    assert r.status_code == 200 and r.json() == {"estate_enabled": False}


async def test_same_origin_passes(browser, world, monkeypatch):
    monkeypatch.delenv("COOKIE_SECURE", raising=False)
    r = await browser.post(DISABLE, headers={"Origin": "http://test"})
    assert r.status_code == 200 and r.json() == {"estate_enabled": False}


async def test_https_deploy_rejects_plain_http_origin(browser, world, monkeypatch):
    """COOKIE_SECURE=true (deploy HTTPS): halaman `http://<host>` palsu dari jaringan tidak dipercaya."""
    monkeypatch.setenv("COOKIE_SECURE", "true")
    await enable(world.b)
    assert _rejected(await browser.post(DISABLE, headers={"Origin": "http://test"}))
    assert _rejected(await browser.post(DISABLE, headers={"Referer": "http://test/app"}))
    assert await flags.is_enabled(world.b.org_id)
    r = await browser.post(DISABLE, headers={"Origin": "https://test"})
    assert r.status_code == 200 and r.json() == {"estate_enabled": False}


async def test_cross_site_fetch_metadata_rejected_without_origin(browser, world):
    """Tanpa Origin/Referer, `Sec-Fetch-Site` dari peramban tetap dicek."""
    await enable(world.b)
    for site in ("cross-site", "same-site"):
        assert _rejected(await browser.post(DISABLE, headers={"Sec-Fetch-Site": site})), site
    assert await flags.is_enabled(world.b.org_id)
    r = await browser.post(DISABLE, headers={"Sec-Fetch-Site": "same-origin"})
    assert r.status_code == 200


@pytest.mark.parametrize("method", ["PROPFIND", "LOCK", "FOO"])
async def test_any_method_except_get_head_options_is_checked(method):
    scope = {"type": "http", "method": method, "path": "/", "query_string": b"",
             "headers": [(b"host", b"test"), (b"origin", EVIL.encode())]}
    with pytest.raises(errors.CrossOriginRejected):
        await require_same_origin(Request(scope))
    for safe in ("GET", "HEAD", "OPTIONS"):
        await require_same_origin(Request({**scope, "method": safe}))


async def test_request_without_origin_passes(browser, world):
    """curl/skrip tidak mengirim Origin dan tidak bisa menunggangi cookie korban."""
    r = await browser.post(DISABLE)
    assert r.status_code == 200


async def test_trusted_origins_from_env(browser, world, monkeypatch):
    monkeypatch.setenv("CORS_ORIGINS", "https://app.example, https://lain.example/")
    assert (await browser.post(DISABLE, headers={"Origin": "https://lain.example"})).status_code == 200
    monkeypatch.setenv("CORS_ORIGINS", "")
    monkeypatch.setenv("ESTATE_TRUSTED_ORIGINS", "https://mitra.example")
    assert (await browser.post(DISABLE, headers={"Origin": "https://MITRA.example"})).status_code == 200
    assert _rejected(await browser.post(DISABLE, headers={"Origin": "https://app.example"}))


async def test_wildcard_and_null_never_trusted(browser, world, monkeypatch):
    monkeypatch.setenv("CORS_ORIGINS", "*,null")
    assert _rejected(await browser.post(DISABLE, headers={"Origin": EVIL}))
    assert _rejected(await browser.post(DISABLE, headers={"Origin": "null"}))


async def test_read_routes_ignore_origin(browser, world):
    await enable(world.b)
    r = await browser.get(f"/api/manager/v1/estates/{world.b.estate_id}", headers={"Origin": EVIL})
    assert r.status_code == 200
    assert (await browser.get("/api/estate/ready", headers={"Origin": EVIL})).status_code in (200, 503)
