import secrets

import pytest_asyncio

import seed
from db import db, ORG_ID

OWNER_NUSA = "owner@nusaproperti.co.id"


@pytest_asyncio.fixture(autouse=True)
async def _pulihkan_matriks():
    """Uji ini menyentuh matriks izin global; kembalikan persis seperti semula."""
    sebelum = await db.permission_settings.find_one({"key": "rbac_matrix"})
    yield
    await db.permission_settings.delete_one({"key": "rbac_matrix"})
    if sebelum:
        await db.permission_settings.insert_one(sebelum)
    import rbac
    await rbac.load_custom_roles(force=True)


async def uid(email):
    return (await db.users.find_one({"email": email}))["id"]


async def test_t07_owner_cannot_promote_self_to_super_admin(client, login, auth):
    h = auth(await login(OWNER_NUSA))
    r = await client.put(f"/api/admin/users/{await uid(OWNER_NUSA)}", json={"role": "super_admin"}, headers=h)
    assert r.status_code == 403 and "CLI" in r.json()["detail"]
    assert (await client.post(f"/api/admin/orgs/{ORG_ID}/switch", headers=h)).status_code == 403
    assert (await db.users.find_one({"email": OWNER_NUSA}))["role"] == "owner"


async def test_t08_owner_cannot_reset_other_org_user_password(client, login, auth):
    h = auth(await login(OWNER_NUSA))
    baru = secrets.token_urlsafe(12)
    r = await client.put(f"/api/admin/users/{await uid('sales@sipro.co.id')}", json={"password": baru}, headers=h)
    assert r.status_code == 404
    bad = await client.post("/api/auth/login", json={"email": "sales@sipro.co.id", "password": baru})
    assert bad.status_code == 401


async def test_t09_owner_cannot_create_super_admin(client, login, auth):
    body = {"name": "X", "email": f"x{secrets.token_hex(3)}@uji.example.com",
            "password": secrets.token_urlsafe(12), "role": "super_admin"}
    r = await client.post("/api/admin/users", json=body, headers=auth(await login("owner@sipro.co.id")))
    assert r.status_code == 403
    assert not await db.users.find_one({"email": body["email"]})


async def test_super_admin_hidden_and_untouchable_for_owner(client, login, auth):
    h = auth(await login("owner@sipro.co.id"))
    rows = (await client.get("/api/admin/users?limit=200", headers=h)).json()
    assert all(r["role"] != "super_admin" for r in rows["data"])
    assert rows["total"] == len(rows["data"])
    sa = await uid(seed.SUPERADMIN_EMAIL)
    assert (await client.put(f"/api/admin/users/{sa}", json={"is_active": False}, headers=h)).status_code == 404
    assert (await db.users.find_one({"id": sa}))["is_active"] is not False


async def test_super_admin_cannot_grant_super_admin_via_api(client, login, auth):
    h = auth(await login(seed.SUPERADMIN_EMAIL))
    r = await client.put(f"/api/admin/users/{await uid('manager@sipro.co.id')}", json={"role": "super_admin"}, headers=h)
    assert r.status_code == 403
    sa = await uid(seed.SUPERADMIN_EMAIL)
    r = await client.put(f"/api/admin/users/{sa}", json={"role": "owner"}, headers=h)
    assert r.status_code == 403
    email = f"u{secrets.token_hex(3)}@uji.example.com"
    r = await client.post("/api/admin/users", json={"name": "Uji", "email": email,
                          "password": secrets.token_urlsafe(12), "role": "finance"}, headers=h)
    assert r.status_code == 200, r.text
    r = await client.put(f"/api/admin/users/{r.json()['data']['id']}", json={"role": "sales"}, headers=h)
    assert r.status_code == 200


async def test_owner_still_manages_normal_users_but_not_own_role(client, login, auth):
    h = auth(await login("owner@sipro.co.id"))
    email, pw = f"u{secrets.token_hex(3)}@uji.example.com", secrets.token_urlsafe(12)
    r = await client.post("/api/admin/users", json={"name": "Uji", "email": email, "password": pw, "role": "sales"}, headers=h)
    assert r.status_code == 200, r.text
    i = r.json()["data"]["id"]
    assert (await client.put(f"/api/admin/users/{i}", json={"role": "finance"}, headers=h)).status_code == 200
    pw2 = secrets.token_urlsafe(12)
    assert (await client.put(f"/api/admin/users/{i}", json={"password": pw2}, headers=h)).status_code == 200
    assert (await client.post("/api/auth/login", json={"email": email, "password": pw2})).status_code == 200
    me = await uid("owner@sipro.co.id")
    assert (await client.put(f"/api/admin/users/{me}", json={"role": "sales"}, headers=h)).status_code == 403


async def test_non_owner_cannot_touch_owner_accounts(client, login, auth):
    await db.permission_settings.update_one(
        {"key": "rbac_matrix"}, {"$set": {"key": "rbac_matrix", "matrix": {"users": {"sales_manager": ["view", "create", "update"]}}}}, upsert=True)
    try:
        h = auth(await login("manager@sipro.co.id"))
        o = await uid("owner@sipro.co.id")
        assert (await client.put(f"/api/admin/users/{o}", json={"password": secrets.token_urlsafe(12)}, headers=h)).status_code == 403
        assert (await client.put(f"/api/admin/users/{o}", json={"role": "sales"}, headers=h)).status_code == 403
        body = {"name": "X", "email": f"x{secrets.token_hex(3)}@uji.example.com", "password": secrets.token_urlsafe(12), "role": "owner"}
        assert (await client.post("/api/admin/users", json=body, headers=h)).status_code == 403
    finally:
        pass


async def test_t10_owner_cannot_edit_global_matrix_when_multi_org(client, login, auth):
    h = auth(await login(OWNER_NUSA))
    m = (await client.get("/api/admin/permissions", headers=h)).json()["data"]["matrix"]
    m.setdefault("audit_logs", {})["sales"] = ["view"]
    assert (await client.put("/api/admin/permissions", json={"matrix": m}, headers=h)).status_code == 403
    hs = auth(await login("sales@sipro.co.id"))
    assert (await client.get("/api/admin/audit-logs", headers=hs)).status_code == 403
    hp = auth(await login("owner@sipro.co.id"))
    assert (await client.post("/api/admin/roles", json={"code": "peran_uji", "label": "Uji"}, headers=hp)).status_code == 403
    assert (await client.put("/api/admin/roles/peran_uji", json={"label": "Label uji"}, headers=hp)).status_code == 403
    assert (await client.delete("/api/admin/roles/peran_uji", headers=hp)).status_code == 403
    assert (await client.put("/api/admin/rab-sections", json={"sections": {}}, headers=hp)).status_code == 403


async def test_single_org_owner_can_edit_matrix(client, login, auth):
    nusa = await db.orgs.find_one({"id": "org-nusa"})
    await db.orgs.delete_one({"id": "org-nusa"})
    try:
        h = auth(await login("owner@sipro.co.id"))
        m = (await client.get("/api/admin/permissions", headers=h)).json()["data"]["matrix"]
        assert (await client.put("/api/admin/permissions", json={"matrix": m}, headers=h)).status_code == 200
    finally:
        await db.orgs.insert_one(nusa)


async def test_super_admin_can_edit_matrix_multi_org(client, login, auth):
    h = auth(await login(seed.SUPERADMIN_EMAIL))
    m = (await client.get("/api/admin/permissions", headers=h)).json()["data"]["matrix"]
    assert (await client.put("/api/admin/permissions", json={"matrix": m}, headers=h)).status_code == 200
