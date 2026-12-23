"""CSRF legacy (ADR 0016): rute tulis menolak permintaan peramban dari situs lain."""
import asyncio
import logging
import re

import httpx
import pytest
import pytest_asyncio
from starlette.requests import Request

import csrf_guard
from db import db, ORG_ID

ASING = "https://situs-asing.example"
UNSAFE = {"POST", "PUT", "PATCH", "DELETE"}
WEBHOOKS = {
    "/api/webhooks/meta-lead", "/api/webhooks/wa", "/api/webhooks/google-lead", "/api/webhooks/tiktok-lead",
    "/api/webhooks/web", "/api/webhooks/partner/{partner_id}", "/api/webhooks/wa-gateway/{secret}",
}


def _rute_tulis(app) -> list[tuple[str, str]]:
    return [(m, r.path) for r in app.routes if hasattr(r, "path")
            for m in sorted((getattr(r, "methods", None) or set()) & UNSAFE)]


@pytest_asyncio.fixture
async def peramban(app, login):
    """Klien bersesi cookie owner, seperti peramban korban."""
    token = await login("owner@sipro.co.id")
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test",
                                 cookies={"access_token": token}) as c:
        yield c


async def test_every_write_route_rejects_foreign_origin(app, peramban):
    rute = _rute_tulis(app)
    assert len(rute) > 500 and ("POST", "/api/auth/login") in rute
    lolos = []
    for method, path in rute:
        if path in WEBHOOKS:
            continue
        r = await peramban.request(method, re.sub(r"\{[^}]+\}", "x", path), headers={"Origin": ASING})
        if r.status_code != 403 or not ("situs lain" in r.text or "cross_origin_rejected" in r.text):
            lolos.append((method, path, r.status_code))
    assert lolos == []


async def test_only_webhooks_and_estate_are_exempt(app):
    """Rute baru di bawah awalan yang dikecualikan harus disengaja: webhook tidak memakai cookie sesi."""
    from estate import public_api

    assert csrf_guard.WEBHOOK_PREFIX == "/api/webhooks/"
    assert {p for _, p in _rute_tulis(app) if p.startswith(csrf_guard.WEBHOOK_PREFIX)} == WEBHOOKS
    assert csrf_guard.ESTATE_PREFIXES == public_api.ROUTE_PREFIXES


async def test_foreign_form_with_staff_cookie_changes_nothing(peramban):
    sebelum = await db.data_backups.count_documents({"org_id": ORG_ID})
    r = await peramban.post("/api/data-mgmt/snapshots", data={"label": "asing"}, headers={"Origin": ASING})
    assert r.status_code == 403 and "situs lain" in r.json()["detail"]
    assert await db.data_backups.count_documents({"org_id": ORG_ID}) == sebelum


async def test_own_origin_still_works_for_login_and_forms(peramban, client):
    import os

    r = await client.post("/api/auth/login", headers={"Origin": "http://test"},
                          json={"email": "owner@sipro.co.id", "password": os.environ["DEMO_USER_PASSWORD"]})
    assert r.status_code == 200
    arsip = b'{"meta": {"format": "sipro-backup", "version": 1}, "data": {}}'
    r = await peramban.post("/api/data-mgmt/restore/inspect", headers={"Origin": "http://test"},
                            files={"file": ("a.json", arsip, "application/json")})
    assert r.status_code == 200, r.text


async def test_webhook_accepts_foreign_origin(client):
    r = await client.post("/api/webhooks/wa-gateway/bukan-rahasia", json={}, headers={"Origin": ASING})
    assert "situs lain" not in r.text


async def test_reads_ignore_origin(peramban):
    assert (await peramban.get("/api/auth/me", headers={"Origin": ASING})).status_code == 200


async def test_trusted_origin_can_read_response_through_cors(app):
    """Penjaga dipasang di dalam CORS: preflight dijawab CORS, bukan ditolak penjaga."""
    names = [m.cls.__name__ for m in app.user_middleware]
    assert names.index("CORSMiddleware") < names.index("CsrfGuard")


async def test_rejection_is_logged_without_credentials(peramban, caplog):
    with caplog.at_level(logging.WARNING, logger="sipro.csrf"):
        await peramban.post("/api/auth/logout", headers={"Origin": ASING})
    [rec] = [r for r in caplog.records if r.name == "sipro.csrf"]
    pesan = rec.getMessage()
    assert "/api/auth/logout" in pesan and ASING in pesan
    assert peramban.cookies["access_token"] not in pesan


async def test_streaming_is_not_buffered():
    """Copilot memakai SSE: potongan pertama harus keluar sebelum potongan kedua dibuat."""
    lanjut, terkirim = asyncio.Event(), asyncio.Queue()

    async def aplikasi(scope, receive, send):
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"satu", "more_body": True})
        await lanjut.wait()
        await send({"type": "http.response.body", "body": b"dua"})

    scope = {"type": "http", "method": "POST", "path": "/api/x", "headers": [(b"host", b"test")]}
    tugas = asyncio.create_task(csrf_guard.CsrfGuard(aplikasi)(scope, None, terkirim.put))
    await asyncio.wait_for(terkirim.get(), 2)
    assert (await asyncio.wait_for(terkirim.get(), 2))["body"] == b"satu"
    lanjut.set()
    await tugas


# (nama, header, env, lolos)
KASUS = [
    ("tanpa header peramban", {}, {}, True),
    ("asal sendiri http di dev", {"origin": "http://test"}, {}, True),
    ("asal sendiri https", {"origin": "https://test"}, {"COOKIE_SECURE": "true"}, True),
    ("asal sendiri huruf besar dan garis miring", {"origin": "HTTPS://TEST/"}, {}, True),
    ("http palsu di deploy https", {"origin": "http://test"}, {"COOKIE_SECURE": "true"}, False),
    ("asing", {"origin": ASING}, {}, False),
    ("subdomain saudara", {"origin": "https://demo.test"}, {}, False),
    ("awalan mirip", {"origin": "https://test.situs-asing.example"}, {}, False),
    ("port lain", {"origin": "https://test:8443"}, {}, False),
    ("null", {"origin": "null"}, {"CORS_ORIGINS": "null"}, False),
    ("kosong", {"origin": ""}, {"CORS_ORIGINS": ","}, False),
    ("bintang tidak dipercaya", {"origin": ASING}, {"CORS_ORIGINS": "*"}, False),
    ("terdaftar di CORS", {"origin": "https://app.example"}, {"CORS_ORIGINS": "https://lain.example, https://APP.example/"},
     True),
    ("referer asing", {"referer": f"{ASING}/halaman"}, {}, False),
    ("referer sendiri", {"referer": "https://test/app"}, {}, True),
    ("referer bukan url", {"referer": "bukan-url"}, {}, False),
    ("origin menang atas referer", {"origin": ASING, "referer": "https://test/app"}, {}, False),
    ("sec-fetch lintas situs", {"sec-fetch-site": "cross-site"}, {}, False),
    ("sec-fetch subdomain", {"sec-fetch-site": "same-site"}, {}, False),
    ("sec-fetch sendiri", {"sec-fetch-site": "same-origin"}, {}, True),
]


@pytest.mark.parametrize(("nama", "headers", "env", "lolos"), KASUS, ids=[k[0] for k in KASUS])
async def test_same_verdict_as_estate_guard(monkeypatch, nama, headers, env, lolos):
    """Kode kedua penjaga sengaja terpisah (ADR 0016); aturannya tidak boleh berbeda."""
    from estate.api.deps import require_same_origin
    from platform_data.errors import CrossOriginRejected

    for k in ("CORS_ORIGINS", "ESTATE_TRUSTED_ORIGINS", "COOKIE_SECURE"):
        monkeypatch.setenv(k, env.get(k, ""))
    raw = [(b"host", b"test"), *((k.encode(), v.encode()) for k, v in headers.items())]
    req = Request({"type": "http", "method": "POST", "path": "/api/x", "query_string": b"", "headers": raw})
    assert (csrf_guard.foreign_origin("POST", req.headers) is None) is lolos
    try:
        await require_same_origin(req)
        estate = True
    except CrossOriginRejected:
        estate = False
    assert estate is lolos


@pytest.mark.parametrize("asal", ["http://localhost:3000", "http://127.0.0.1:5173"])
def test_localhost_is_trusted_only_in_dev(monkeypatch, asal):
    from starlette.datastructures import Headers

    h = Headers({"host": "localhost:8001", "origin": asal})
    monkeypatch.setenv("CORS_ORIGINS", "*")
    monkeypatch.setenv("COOKIE_SECURE", "")
    assert csrf_guard.foreign_origin("POST", h) is None
    mirip = Headers({"host": "localhost:8001", "origin": "http://localhost.situs-asing.example"})
    assert csrf_guard.foreign_origin("POST", mirip) is not None
    monkeypatch.setenv("COOKIE_SECURE", "true")
    assert csrf_guard.foreign_origin("POST", h) is not None


@pytest.mark.parametrize(("method", "lolos"), [("GET", True), ("HEAD", True), ("OPTIONS", True), ("LOCK", False)])
def test_every_method_except_reads_is_checked(method, lolos):
    from starlette.datastructures import Headers

    assert (csrf_guard.foreign_origin(method, Headers({"host": "test", "origin": ASING})) is None) is lolos
