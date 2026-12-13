"""Kerangka uji estate: in-process ke MongoDB replica set. Env diset SEBELUM `db`/`server` diimpor."""

import os
import secrets
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace
from typing import Any

DB_NAME = os.environ.get("ESTATE_TEST_DB") or f"pd_test_{secrets.token_hex(4)}"
if not os.environ.get("MONGO_URL"):
    raise SystemExit(
        "MONGO_URL wajib (replica set). Jalankan scripts/dev/mongo_rs_init.py lalu "
        "set MONGO_URL ke replica set itu (lihat backend/tests_ai/README.md)."
    )
os.environ["DB_NAME"] = DB_NAME
for _k in ("JWT_SECRET", "SUPERADMIN_PASSWORD", "DEMO_USER_PASSWORD", "PORTAL_OTP_PEPPER"):
    os.environ[_k] = secrets.token_urlsafe(32)
os.environ["SEED_DEMO_USERS"] = "true"
os.environ["AI_WORKER"] = "off"
os.environ["STORAGE_PROVIDER"] = "mongo"
os.environ["BACKUP_DIR"] = tempfile.mkdtemp()
os.environ["PD_TEST_FAILPOINTS"] = "1"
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
from estate import jobs, public_api  # noqa: E402,F401 - memuat spec estate ke registry di semua tes


def pytest_sessionstart(session):
    c = pymongo.MongoClient(os.environ["MONGO_URL"], serverSelectionTimeoutMS=3000)
    try:
        hello = c.admin.command("hello")
    except pymongo.errors.PyMongoError as exc:
        pytest.exit(f"tests_estate: MongoDB tidak terjangkau ({type(exc).__name__}).", returncode=3)
    finally:
        c.close()
    if not hello.get("setName"):
        pytest.exit(
            "tests_estate butuh MongoDB replica set — jalankan scripts/dev/mongo_rs_init.py "
            "(lihat backend/tests_ai/README.md)",
            returncode=3,
        )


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
async def schema(_pd_session):
    """Validator + indeks semua spec terdaftar terpasang di DB uji."""
    from platform_data import indexes, registry

    problems = await indexes.install_all(registry.load_all())
    assert problems == []


@pytest.fixture(autouse=True)
def _fresh_readiness():
    """Cache kesiapan 5 detik tidak boleh bocor antar tes."""
    from platform_data import readiness

    readiness.invalidate()
    yield
    readiness.invalidate()


@pytest.fixture
def ctx_a():
    from platform_data.repo import Ctx
    from platform_data.schema import ActorRef

    return Ctx(org_id=f"org-a-{secrets.token_hex(4)}", actor=ActorRef(type="staff", id="u-a"))


@pytest.fixture
def ctx_b():
    from platform_data.repo import Ctx
    from platform_data.schema import ActorRef

    return Ctx(org_id=f"org-b-{secrets.token_hex(4)}", actor=ActorRef(type="staff", id="u-b"))


@pytest_asyncio.fixture
async def probe():
    from platform_data.testing.specs import installed_spec, probe_spec

    async with installed_spec(probe_spec(f"tst_probe_{secrets.token_hex(4)}", estate_scoped=True)) as spec:
        yield spec


@pytest_asyncio.fixture
async def probe_repo(probe, ctx_a):
    from dataclasses import replace

    from platform_data import repo

    return repo.scoped(probe, replace(ctx_a, estate_id="e1"))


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
async def login(client):
    import seed

    async def _login(email: str, password: str | None = None) -> str:
        if password is None:
            password = (
                os.environ["SUPERADMIN_PASSWORD"]
                if email.lower() == seed.SUPERADMIN_EMAIL
                else os.environ["DEMO_USER_PASSWORD"]
            )
        r = await client.post("/api/auth/login", json={"email": email, "password": password})
        assert r.status_code == 200, r.text
        return r.json()["access_token"]

    return _login


@pytest_asyncio.fixture(scope="session")
async def world(app, client, login):
    """Dua org (A seed, B uji) dengan proyek, kawasan, dan flag menyala; sekali per sesi."""
    from estate_world import build_world

    return await build_world(client, login)


@dataclass
class RefsWorld:
    spec: Any
    ids: SimpleNamespace  # project, unit, customer, deal, handover (legacy org A)


@pytest_asyncio.fixture
async def refs(world):
    """Unit, pelanggan, deal, BAST legacy org A + 1 dokumen spec uji yang merujuk unit/pelanggan/BAST."""
    from core_utils import new_id
    from db import db
    from platform_data import repo, tx
    from platform_data.schema import ActorRef
    from platform_data.testing.specs import ProbeModel, installed_spec, probe_spec

    class RefsModel(ProbeModel):
        unit_id: str
        customer_id: str
        handover_id: str

    org = world.a.org_id
    ids = SimpleNamespace(
        project=new_id(), unit=new_id(), customer=new_id(), deal=new_id(), handover=new_id()
    )
    tag = secrets.token_hex(3).upper()
    common = {"org_id": org, "project_id": ids.project}
    legacy = {
        "projects": {"id": ids.project, "org_id": org, "name": "Proyek Rujukan", "code": f"REF{tag}"},
        "units": {"id": ids.unit, **common, "code": f"R-{tag}", "status": "available"},
        "customers": {
            "id": ids.customer,
            "org_id": org,
            "name": "Pelanggan Rujukan",
            "nik": f"{secrets.randbelow(10**16):016d}",
        },
        "deals": {"id": ids.deal, **common, "unit_id": ids.unit, "customer_id": ids.customer},
        "unit_handovers": {
            "id": ids.handover,
            **common,
            "unit_id": ids.unit,
            "deal_id": ids.deal,
            "customer_id": ids.customer,
            "number": f"BAST-{tag}",
        },
    }
    spec = probe_spec(
        "tst_refs",
        legacy_refs={"unit": "unit_id", "customer": "customer_id", "handover": "handover_id"},
        model=RefsModel,
    )
    ref = RefsModel(name="rujukan", unit_id=ids.unit, customer_id=ids.customer, handover_id=ids.handover)
    try:
        for coll, doc in legacy.items():
            await db[coll].insert_one(dict(doc))
        async with installed_spec(spec):
            r = repo.scoped(spec, repo.Ctx(org_id=org, actor=ActorRef(type="system", id="uji")))
            await tx.run_in_transaction(lambda s: r.insert(ref, session=s))
            yield RefsWorld(spec, ids)
    finally:
        for coll, d in legacy.items():
            await db[coll].delete_many({"id": d["id"], "org_id": org})
