"""Kerangka uji keamanan P0: aplikasi in-process (tanpa server HTTP) ke MongoDB lokal."""
import os
import secrets
import sys
import tempfile
from pathlib import Path

# Env harus diset SEBELUM `server`/`db` diimpor.
DB_NAME = os.environ.get("SEC_TEST_DB", "estora_sec_test")
if not os.environ.get("MONGO_URL"):
    raise SystemExit("Set MONGO_URL ke MongoDB lokal uji sebelum menjalankan tests_security.")
os.environ["DB_NAME"] = DB_NAME
os.environ.setdefault("JWT_SECRET", secrets.token_urlsafe(48))
os.environ.setdefault("SUPERADMIN_PASSWORD", secrets.token_urlsafe(18))
os.environ.setdefault("DEMO_USER_PASSWORD", secrets.token_urlsafe(18))
os.environ["SEED_DEMO_USERS"] = "true"
os.environ["AI_WORKER"] = "off"
os.environ.setdefault("STORAGE_PROVIDER", "mongo")
os.environ["BACKUP_DIR"] = tempfile.mkdtemp(prefix="sec-backup-")
# String kosong (bukan di-pop): load_dotenv tidak menimpa kunci yang ada, tetapi mengisi yang hilang.
for _k in ("ENV", "DEMO_MODE", "PORTAL_MASTER_OTP", "PORTAL_OTP_PEPPER", "WHATSAPP_TOKEN",
           "WHATSAPP_PHONE_ID", "WHATSAPP_VERIFY_TOKEN", "ANTHROPIC_API_KEY", "EMERGENT_LLM_KEY"):
    os.environ[_k] = ""
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import httpx  # noqa: E402
import pytest  # noqa: E402
import pytest_asyncio  # noqa: E402


@pytest_asyncio.fixture(scope="session")
async def app():
    import server
    from db import client as mongo
    await mongo.drop_database(DB_NAME)  # hanya DB milik harness ini; run bisa diulang
    async with server.app.router.lifespan_context(server.app):
        yield server.app
    try:
        import engine
        if engine._scheduler:
            engine._scheduler.shutdown(wait=False)
    except Exception:
        pass


@pytest_asyncio.fixture(scope="session")
async def client(app):
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


@pytest_asyncio.fixture(scope="session")
async def login(client):
    import seed

    async def _login(email: str, password: str = None) -> str:
        if password is None:
            password = (os.environ["SUPERADMIN_PASSWORD"] if email.lower() == seed.SUPERADMIN_EMAIL
                        else os.environ["DEMO_USER_PASSWORD"])
        r = await client.post("/api/auth/login", json={"email": email, "password": password})
        assert r.status_code == 200, r.text
        return r.json()["access_token"]
    return _login


@pytest.fixture(scope="session")
def auth():
    return lambda token: {"Authorization": f"Bearer {token}"}


@pytest.fixture
def prod(monkeypatch):
    monkeypatch.setenv("ENV", "production")
    monkeypatch.setenv("DEMO_MODE", "")


@pytest.fixture
def wa_live(monkeypatch):
    """WA resmi dianggap live DAN OTP bisa sampai (kanal aktif, template OTP approved), tanpa
    jaringan: OTP portal boleh diterbitkan di produksi. Pengiriman tetap lewat adapter simulasi."""
    import portal_otp

    async def _tidak(org_id, cfg=None):
        return False

    async def _ya(org_id, cfg=None):
        return True
    monkeypatch.setattr(portal_otp, "wa_simulated", _tidak)
    monkeypatch.setattr(portal_otp, "otp_deliverable", _ya)


@pytest_asyncio.fixture(autouse=True)
async def _bersih(client):
    import rate_limit
    client.cookies.clear()
    rate_limit.reset_all()
    yield
    rate_limit.reset_all()


@pytest.fixture
def codes(monkeypatch):
    import portal_otp
    c = {6: "".join(str(secrets.randbelow(10)) for _ in range(6)),
         8: "".join(str(secrets.randbelow(10)) for _ in range(8))}
    monkeypatch.setattr(portal_otp, "new_code", lambda digits: c[digits])
    return c


@pytest_asyncio.fixture
async def make_customer(client):
    from db import db, ORG_ID
    from core_utils import new_id, now_iso

    async def _make(org=ORG_ID, phone=True, email=None):
        doc = {"id": new_id(), "org_id": org, "name": "Pembeli Uji " + secrets.token_hex(2),
               "phone": ("+62812" + "".join(str(secrets.randbelow(10)) for _ in range(8))) if phone else None,
               "email": email, "created_at": now_iso()}
        await db.customers.insert_one(dict(doc))
        return doc
    return _make
