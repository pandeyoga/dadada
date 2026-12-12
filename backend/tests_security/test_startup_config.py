import hashlib, re, secrets
from pathlib import Path
import pytest
import runtime_config as rc
import seed
from db import db

BACKEND = Path(__file__).resolve().parent.parent
kuat = lambda: secrets.token_urlsafe(48)

def _prod(mp, **env):
    mp.setenv("ENV", "production")
    for k in ("DEMO_MODE", "PORTAL_MASTER_OTP", "SEED_DEMO_USERS"):
        mp.setenv(k, "")
    for k, v in env.items():
        mp.setenv(k, v)

def test_validate_startup_production_rejects_missing_or_short_jwt(monkeypatch):
    _prod(monkeypatch, JWT_SECRET="", SUPERADMIN_PASSWORD=kuat())
    with pytest.raises(rc.StartupConfigError, match="JWT_SECRET"):
        rc.validate_startup()
    monkeypatch.setenv("JWT_SECRET", secrets.token_hex(8))          # 16 karakter < 32
    with pytest.raises(rc.StartupConfigError, match="JWT_SECRET"):
        rc.validate_startup()

def test_validate_startup_production_rejects_weak_superadmin_password(monkeypatch):
    _prod(monkeypatch, JWT_SECRET=kuat(), SUPERADMIN_PASSWORD="")
    with pytest.raises(rc.StartupConfigError, match="SUPERADMIN_PASSWORD"):
        rc.validate_startup()
    monkeypatch.setenv("SUPERADMIN_PASSWORD", secrets.token_hex(4))  # 8 karakter < 12
    with pytest.raises(rc.StartupConfigError, match="SUPERADMIN_PASSWORD"):
        rc.validate_startup()

def test_validate_startup_rejects_blocklisted_digest(monkeypatch):
    v = kuat()
    monkeypatch.setattr(rc, "KNOWN_WEAK_SHA256", rc.KNOWN_WEAK_SHA256 | {hashlib.sha256(v.encode()).hexdigest()})
    _prod(monkeypatch, JWT_SECRET=v, SUPERADMIN_PASSWORD=kuat())
    with pytest.raises(rc.StartupConfigError, match="JWT_SECRET"):
        rc.validate_startup()
    assert len(rc.KNOWN_WEAK_SHA256) >= 7 and all(re.fullmatch(r"[0-9a-f]{64}", d) for d in rc.KNOWN_WEAK_SHA256)

def test_validate_startup_warns_ignored_shortcuts_and_demo_mode(monkeypatch):
    _prod(monkeypatch, JWT_SECRET=kuat(), SUPERADMIN_PASSWORD=kuat(),
          PORTAL_MASTER_OTP=str(secrets.randbelow(900000) + 100000), SEED_DEMO_USERS="true")
    w = " ".join(rc.validate_startup())
    assert "PORTAL_MASTER_OTP" in w and "SEED_DEMO_USERS" in w and "diabaikan" in w
    monkeypatch.setenv("DEMO_MODE", "true"); monkeypatch.setenv("DEMO_USER_PASSWORD", kuat())
    assert any("DEMO_MODE" in x for x in rc.validate_startup())

def test_validate_startup_dev_never_raises(monkeypatch):
    monkeypatch.setenv("ENV", ""); monkeypatch.setenv("JWT_SECRET", "x")
    assert isinstance(rc.validate_startup(), list)

async def test_lifespan_refuses_production_with_weak_secret(app, monkeypatch):
    import server
    _prod(monkeypatch, JWT_SECRET=secrets.token_hex(4), SUPERADMIN_PASSWORD=kuat())
    with pytest.raises(rc.StartupConfigError):
        async with server.app.router.lifespan_context(server.app):
            pass

def test_no_secret_defaults_in_backend_code():
    pola = re.compile(r'environ\.get\(\s*"(SUPERADMIN_PASSWORD|PORTAL_MASTER_OTP|JWT_SECRET|DEMO_USER_PASSWORD)"\s*,\s*["\']')
    berkas = [p for p in BACKEND.rglob("*.py") if not re.search(r"(^|/)(tests\w*|backend_test\w*|test_\w+)", str(p.relative_to(BACKEND)))]
    assert [str(p) for p in berkas if pola.search(p.read_text())] == []
    assert not re.search(r'^TEST_PASSWORD\s*=\s*"', (BACKEND / "seed.py").read_text(), re.M)

async def test_t02_no_builtin_superadmin_password(app, monkeypatch):
    email = f"sa-{secrets.token_hex(4)}@uji.local"
    monkeypatch.setenv("SUPERADMIN_EMAIL", email); monkeypatch.setenv("SUPERADMIN_RENAME_FROM", "")
    monkeypatch.delenv("SUPERADMIN_PASSWORD")
    assert await seed.ensure_superadmin() == "skipped"
    assert await db.users.find_one({"email": email}) is None

async def test_ensure_superadmin_never_resets_existing_password(client, login, monkeypatch):
    lama, baru = seed.SUPERADMIN_PASSWORD, kuat()
    monkeypatch.setenv("SUPERADMIN_PASSWORD", baru)
    assert await seed.ensure_superadmin() == "exists"
    assert await login(seed.SUPERADMIN_EMAIL, lama)
    r = await client.post("/api/auth/login", json={"email": seed.SUPERADMIN_EMAIL, "password": baru})
    assert r.status_code == 401

def test_demo_users_need_demo_mode_in_production(monkeypatch):
    _prod(monkeypatch, SEED_DEMO_USERS="true", DEMO_USER_PASSWORD=kuat())
    assert rc.seed_demo_users_enabled() is False
    monkeypatch.setenv("DEMO_MODE", "true")
    assert rc.seed_demo_users_enabled() is True

async def test_auth_me_demo_data_follows_runtime_config(client, login, auth, monkeypatch):
    h = auth(await login("owner@sipro.co.id"))
    assert (await client.get("/api/auth/me", headers=h)).json()["data"]["demo_data"] is True
    monkeypatch.setenv("ENV", "production")
    assert (await client.get("/api/auth/me", headers=h)).json()["data"]["demo_data"] is False
