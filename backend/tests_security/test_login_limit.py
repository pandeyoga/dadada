import hashlib
import logging
import os
import secrets

import pytest_asyncio

EMAIL = "sales@sipro.co.id"


def _bad():
    return {"email": EMAIL, "password": "salah-" + secrets.token_hex(4)}


async def test_t01_login_failures_rate_limited(client):
    assert [(await client.post("/api/auth/login", json=_bad())).status_code for _ in range(10)] == [401] * 10
    good = {"email": EMAIL, "password": os.environ["DEMO_USER_PASSWORD"]}
    r = await client.post("/api/auth/login", json=good)
    assert r.status_code == 429 and "Retry-After" in r.headers


async def test_login_success_clears_failure_counter(client):
    for _ in range(3):
        assert (await client.post("/api/auth/login", json=_bad())).status_code == 401
    good = {"email": EMAIL, "password": os.environ["DEMO_USER_PASSWORD"]}
    assert (await client.post("/api/auth/login", json=good)).status_code == 200
    assert [(await client.post("/api/auth/login", json=_bad())).status_code for _ in range(10)] == [401] * 10


async def test_t01_concurrent_wrong_logins_are_capped(client):
    import asyncio
    from collections import Counter
    rs = await asyncio.gather(*[client.post("/api/auth/login", json=_bad()) for _ in range(40)])
    c = Counter(r.status_code for r in rs)
    assert c[401] <= 10 and c[429] == 40 - c[401] and c[401] + c[429] == 40


# ---- I4: sandi bawaan/daftar blokir ditolak di produksi tanpa DEMO_MODE.
PESAN_SANDI_BAWAAN = ("Sandi akun ini adalah sandi bawaan yang sudah tidak diizinkan. "
                      "Minta Owner atau admin platform menggantinya.")


@pytest_asyncio.fixture
async def akun_sandi_bawaan(monkeypatch):
    """Akun dengan sandi yang dimasukkan ke daftar blokir saat uji. Sandi dibangkitkan `secrets`."""
    import runtime_config as rc
    from core_utils import new_id, now_iso
    from db import db, ORG_ID
    from security import hash_password
    pw = secrets.token_urlsafe(16)
    monkeypatch.setattr(rc, "KNOWN_WEAK_SHA256", rc.KNOWN_WEAK_SHA256 | {hashlib.sha256(pw.encode()).hexdigest()})
    doc = {"id": new_id(), "org_id": ORG_ID, "name": "Uji Sandi Bawaan", "role": "sales", "is_active": True,
           "email": f"bawaan{secrets.token_hex(3)}@uji.example.com", "password_hash": hash_password(pw),
           "created_at": now_iso()}
    await db.users.insert_one(dict(doc))
    yield doc["email"], pw
    await db.users.delete_one({"id": doc["id"]})


async def test_i4_blocklisted_password_refused_in_production(client, prod, akun_sandi_bawaan, caplog):
    email, pw = akun_sandi_bawaan
    caplog.set_level(logging.INFO)
    r = await client.post("/api/auth/login", json={"email": email, "password": pw})
    assert r.status_code == 403 and r.json()["detail"] == PESAN_SANDI_BAWAAN
    assert "access_token" not in r.json() and "access_token" not in r.cookies
    bocor = pw in r.text or pw in caplog.text
    assert not bocor, "sandi muncul di respons atau log"


async def test_i4_blocklisted_password_allowed_on_demo_instances(client, prod, akun_sandi_bawaan, monkeypatch):
    email, pw = akun_sandi_bawaan
    monkeypatch.setenv("DEMO_MODE", "true")                     # produksi + DEMO_MODE
    assert (await client.post("/api/auth/login", json={"email": email, "password": pw})).status_code == 200
    monkeypatch.setenv("DEMO_MODE", "")
    monkeypatch.setenv("ENV", "development")                    # bukan produksi
    assert (await client.post("/api/auth/login", json={"email": email, "password": pw})).status_code == 200


async def test_i4_normal_password_unaffected_in_production(client, prod):
    good = {"email": EMAIL, "password": os.environ["DEMO_USER_PASSWORD"]}
    assert (await client.post("/api/auth/login", json=good)).status_code == 200


async def test_i4_blocked_default_login_counts_as_failure_never_resets_limiter(client, prod, akun_sandi_bawaan,
                                                                               monkeypatch):
    email, pw = akun_sandi_bawaan
    monkeypatch.setenv("LOGIN_MAX_FAILURES", "3")
    salah = {"email": email, "password": "salah-" + secrets.token_hex(4)}
    bawaan = {"email": email, "password": pw}
    st = [(await client.post("/api/auth/login", json=x)).status_code for x in (salah, bawaan, salah, bawaan)]
    assert st == [401, 403, 401, 429]       # 403 tidak me-reset hitungan; tetap dihitung satu percobaan
