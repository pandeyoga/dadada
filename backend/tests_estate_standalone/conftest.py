"""Kerangka uji legacy-standalone: in-process ke mongod TANPA replica set.

Env diset SEBELUM `db`/`server` diimpor.
"""

import os
import secrets
import sys
import tempfile
from pathlib import Path

from cryptography.fernet import Fernet

ORG_ID = "org-sa"
OWNER_EMAIL = "owner-sa@uji-sa.example"
DB_NAME = os.environ.get("ESTATE_TEST_DB") or f"pd_sa_test_{secrets.token_hex(4)}"
if not os.environ.get("MONGO_URL"):
    raise SystemExit("MONGO_URL wajib (mongod standalone, tanpa replica set).")
os.environ["DB_NAME"] = DB_NAME
for _k in ("JWT_SECRET", "SUPERADMIN_PASSWORD", "DEMO_USER_PASSWORD", "PORTAL_OTP_PEPPER"):
    os.environ[_k] = secrets.token_urlsafe(32)
os.environ["APP_TOKEN_SECRET"] = secrets.token_urlsafe(48)
os.environ["ESTATE_FIELD_KEY"] = Fernet.generate_key().decode()
os.environ["SEED_DEMO_USERS"] = "true"
os.environ["AI_WORKER"] = "off"
os.environ["STORAGE_PROVIDER"] = "mongo"
os.environ["BACKUP_DIR"] = tempfile.mkdtemp()
# Dikosongkan, bukan dihapus: db.py memanggil load_dotenv yang mengisi kunci yang hilang.
for _k in (
    "ENV",
    "DEMO_MODE",
    "PORTAL_MASTER_OTP",
    "ANTHROPIC_API_KEY",
    "EMERGENT_LLM_KEY",
    "WHATSAPP_TOKEN",
    "WHATSAPP_PHONE_ID",
    "WHATSAPP_VERIFY_TOKEN",
    *[k for k in os.environ if k.startswith("WHATSAPP_")],
):
    os.environ[_k] = ""
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import httpx  # noqa: E402
import pymongo  # noqa: E402
import pytest  # noqa: E402
import pytest_asyncio  # noqa: E402
from estate import jobs, public_api  # noqa: E402,F401 - memuat spec estate ke registry


def pytest_sessionstart(session):
    c = pymongo.MongoClient(os.environ["MONGO_URL"], serverSelectionTimeoutMS=3000)
    try:
        hello = c.admin.command("hello")
    except pymongo.errors.PyMongoError as exc:
        pytest.exit(
            f"tests_estate_standalone: MongoDB tidak terjangkau ({type(exc).__name__}).", returncode=3
        )
    finally:
        c.close()
    if hello.get("setName"):
        pytest.exit("tests_estate_standalone butuh MongoDB TANPA replica set", returncode=3)


@pytest_asyncio.fixture(scope="session", autouse=True)
async def _pd_session():
    from platform_data import tx

    await tx.detect()
    yield
    # Klien `db` bisa sudah ditutup lifespan legacy (client.close()); jatuhkan DB lewat klien sinkron baru.
    c = pymongo.MongoClient(os.environ["MONGO_URL"], serverSelectionTimeoutMS=3000)
    try:
        c.drop_database(DB_NAME)
    finally:
        c.close()


@pytest_asyncio.fixture(scope="session")
async def app(_pd_session):
    """Aplikasi in-process, lifespan penuh; job estate dan waker dimatikan (tes memanggil job langsung)."""
    import engine
    import server
    from platform_data import outbox

    async with server.app.router.lifespan_context(server.app):
        for j in jobs.JOB_IDS:
            engine._scheduler.pause_job(j)
        outbox.set_waker(None)
        yield server.app
    try:
        if engine._scheduler:
            engine._scheduler.shutdown(wait=False)
    except Exception:  # noqa: BLE001, S110
        pass


@pytest_asyncio.fixture(scope="session")
async def client(app):
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


@pytest_asyncio.fixture(scope="session")
async def owner_token(app, client):
    """Owner org `ORG_ID` (tanpa estate): org + user dibuat seperti seed.py, lalu login lewat API."""
    from core_utils import new_id
    from db import db
    from platform_data.bizdate import now_utc
    from security import hash_password

    ts = now_utc().isoformat()
    await db.orgs.update_one(
        {"id": ORG_ID},
        {"$setOnInsert": {"id": ORG_ID, "name": "PT Uji SA", "status": "active", "created_at": ts}},
        upsert=True,
    )
    password = os.environ["DEMO_USER_PASSWORD"]
    await db.users.update_one(
        {"email": OWNER_EMAIL},
        {
            "$setOnInsert": {
                "id": new_id(),
                "org_id": ORG_ID,
                "name": "Owner SA",
                "email": OWNER_EMAIL,
                "role": "owner",
                "phone": None,
                "password_hash": hash_password(password),
                "is_active": True,
                "created_at": ts,
                "updated_at": ts,
            }
        },
        upsert=True,
    )
    r = await client.post("/api/auth/login", json={"email": OWNER_EMAIL, "password": password})
    assert r.status_code == 200, r.text
    return r.json()["access_token"]
