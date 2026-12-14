"""Rute setup kawasan pengelola (Task 5): alur penuh, aktivasi, otorisasi, DTO, idempotensi, peran kawasan."""

from __future__ import annotations

import secrets

import pytest
import pytest_asyncio
from estate.adapters import staff_auth
from estate.api import deps
from estate.identity import setup_service
from helpers import auth, enable, key
from platform_data import bizdate, errors, tx
from platform_data.repo import Ctx
from platform_data.schema import ActorRef

BASE = "/api/manager/v1"
NUMBER = "1234567890"


def _h(token: str, *, idem: bool = True) -> dict:
    return {**auth(token), **({"Idempotency-Key": key()} if idem else {})}


@pytest_asyncio.fixture
async def project_a(world):
    """Proyek legacy baru di org A (satu kawasan per proyek); dibersihkan setelah tes."""
    from core_utils import new_id
    from db import db

    await enable(world.a)
    pid = new_id()
    await db.projects.insert_one(
        {"id": pid, "org_id": world.a.org_id, "name": "Proyek Setup", "code": f"S{secrets.token_hex(3)}"}
    )
    yield pid
    await db.projects.delete_many({"id": pid})


async def _new_estate(client, world, project_id: str) -> dict:
    r = await client.post(
        f"{BASE}/estates",
        json={
            "project_id": project_id,
            "code": f"K-{secrets.token_hex(3).upper()}",
            "name": "Kawasan Setup",
            "kind": "perumahan",
        },
        headers=_h(world.a.owner_token),
    )
    assert r.status_code == 201, r.text
    return r.json()


async def _new_operator(client, world, **over) -> dict:
    body = {
        "kind": "badan_pengelola",
        "legal_name": f"PT Operator {secrets.token_hex(4)}",
        "tax_profile": {"is_pkp": False},
        **over,
    }
    r = await client.post(f"{BASE}/operators", json=body, headers=_h(world.a.owner_token))
    assert r.status_code == 201, r.text
    return r.json()


def _walk_keys(node):
    if isinstance(node, dict):
        for k, v in node.items():
            yield k
            yield from _walk_keys(v)
    elif isinstance(node, list):
        for v in node:
            yield from _walk_keys(v)


async def test_full_setup_then_activate(client, world, project_a):
    owner = world.a.owner_token
    est = await _new_estate(client, world, project_a)
    eid = est["id"]
    assert est["status"] == "setup" and est["version"] >= 1

    r = await client.post(f"{BASE}/estates/{eid}/scopes", json={"cluster_id": None}, headers=_h(owner))
    assert r.status_code == 201, r.text
    assert r.json()["status"] == "active"

    op = await _new_operator(client, world)
    r = await client.post(
        f"{BASE}/operators/{op['id']}/bank-accounts",
        json={
            "bank_code": "BCA",
            "number": NUMBER,
            "holder_name": "PT Operator",
            "purpose": "collection",
            "version": op["version"],
        },
        headers=_h(owner),
    )
    assert r.status_code == 200, r.text
    accounts = r.json()["bank_accounts"]
    assert len(accounts) == 1 and accounts[0]["number_masked"].endswith("7890")
    assert NUMBER not in r.text

    r = await client.post(
        f"{BASE}/estates/{eid}/books",
        json={"operator_id": op["id"], "code": f"BK-{secrets.token_hex(3).upper()}"},
        headers=_h(owner),
    )
    assert r.status_code == 201, r.text
    book = r.json()
    r = await client.post(
        f"{BASE}/estates/{eid}/terms",
        json={
            "operator_id": op["id"],
            "book_id": book["id"],
            "valid_from": "2026-01-01",
            "basis_doc": {"type": "sk", "ref": "SK-001"},
        },
        headers=_h(owner),
    )
    assert r.status_code == 201, r.text

    staff = await _org_staff_id(world.a.org_id)
    r = await client.put(
        f"{BASE}/estates/{eid}/staff",
        json={"assignments": [{"user_id": staff, "roles": ["pengelola_admin"]}]},
        headers=_h(owner),
    )
    assert r.status_code == 200, r.text
    r = await client.get(f"{BASE}/estates/{eid}/staff", headers=_h(owner, idem=False))
    assert [i["user_id"] for i in r.json()["items"]] == [staff]

    r = await client.get(f"{BASE}/estates/{eid}/setup-status", headers=_h(owner, idem=False))
    st = r.json()
    assert st["can_activate"] is False and set(st["missing"]) == {"go_live_period", "escalation_contact"}

    contact = {
        "id": "c1",
        "name": "Jaga",
        "phone_e164": "+628123456789",
        "kind": "estate_emergency",
        "order": 0,
    }
    r = await client.patch(
        f"{BASE}/estates/{eid}",
        json={"go_live_period": "2026-02", "escalation_contacts": [contact], "version": est["version"]},
        headers=_h(owner),
    )
    assert r.status_code == 200, r.text
    patched = r.json()
    assert patched["go_live_period"] == "2026-02" and patched["version"] == est["version"] + 1
    assert patched["escalation_contacts"][0]["name"] == "Jaga"

    r = await client.get(f"{BASE}/estates/{eid}/setup-status", headers=_h(owner, idem=False))
    assert r.json()["can_activate"] is True

    r = await client.post(
        f"{BASE}/estates/{eid}/activate", json={"version": patched["version"]}, headers=_h(owner)
    )
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "active"

    r = await client.get(f"{BASE}/estates", headers=_h(owner, idem=False))
    assert eid in [e["id"] for e in r.json()["items"]]
    r = await client.get(f"{BASE}/estates/{eid}/scopes", headers=_h(owner, idem=False))
    assert len(r.json()["items"]) == 1
    r = await client.get(f"{BASE}/estates/{eid}/books", headers=_h(owner, idem=False))
    assert [b["id"] for b in r.json()["items"]] == [book["id"]]


async def test_end_scope(client, world, project_a):
    owner = world.a.owner_token
    est = await _new_estate(client, world, project_a)
    eid = est["id"]
    r = await client.post(f"{BASE}/estates/{eid}/scopes", json={"cluster_id": None}, headers=_h(owner))
    sc = r.json()
    r = await client.post(
        f"{BASE}/estates/{eid}/scopes/{sc['id']}/end", json={"version": sc["version"]}, headers=_h(owner)
    )
    assert r.status_code == 200 and r.json()["status"] == "ended", r.text


async def test_activate_incomplete_problem(client, world, project_a):
    est = await _new_estate(client, world, project_a)
    r = await client.post(
        f"{BASE}/estates/{est['id']}/activate",
        json={"version": est["version"]},
        headers=_h(world.a.owner_token),
    )
    assert r.status_code == 422
    body = r.json()
    assert r.headers["content-type"].startswith("application/problem+json")
    assert body["code"] == "invalid_request" and body["missing"]


async def test_non_owner_staff_forbidden(client, world):
    await enable(world.a)
    eid, sid, oid = world.a.estate_id, world.a.scope_id, world.a.operator_id
    writes = [
        ("POST", "/estates", {}),
        ("PATCH", f"/estates/{eid}", {"name": "X", "version": 1}),
        ("POST", f"/estates/{eid}/scopes", {"cluster_id": None}),
        ("POST", f"/estates/{eid}/scopes/{sid}/end", {"version": 1}),
        ("POST", "/operators", {}),
        ("POST", f"/operators/{oid}/bank-accounts", {}),
        ("POST", f"/estates/{eid}/books", {}),
        ("POST", f"/estates/{eid}/terms", {}),
        ("PUT", f"/estates/{eid}/staff", {"assignments": []}),
        ("POST", f"/estates/{eid}/activate", {"version": 1}),
    ]
    for method, path, body in writes:
        r = await client.request(method, BASE + path, json=body, headers=_h(world.a.staff_token))
        assert r.status_code == 403, f"{method} {path}: {r.status_code}"
    for path in ("/estates", "/operators", f"/estates/{eid}/scopes", f"/estates/{eid}/setup-status"):
        r = await client.get(BASE + path, headers=_h(world.a.staff_token, idem=False))
        assert r.status_code == 403, path


async def test_dto_never_leaks_secrets(client, world, project_a):
    owner = world.a.owner_token
    est = await _new_estate(client, world, project_a)
    op = await _new_operator(client, world, tax_profile={"is_pkp": True, "npwp": "123456789012345"})
    r = await client.post(
        f"{BASE}/operators/{op['id']}/bank-accounts",
        json={
            "bank_code": "BNI",
            "number": NUMBER,
            "holder_name": "PT",
            "purpose": "expense",
            "version": op["version"],
        },
        headers=_h(owner),
    )
    seen = [est, op, r.json()]
    for path in ("/estates", "/operators", f"/estates/{est['id']}", f"/estates/{est['id']}/setup-status"):
        seen.append((await client.get(BASE + path, headers=_h(owner, idem=False))).json())
    for doc in seen:
        for k in _walk_keys(doc):
            assert k != "_id" and not k.endswith(("_enc", "_hash", "_hmac")), k
    dumped = str(seen)
    assert NUMBER not in dumped and "123456789012345" not in dumped


async def test_validation_does_not_echo_values(client, world):
    await enable(world.a)
    op = world.a.operator_id
    r = await client.post(
        f"{BASE}/operators/{op}/bank-accounts",
        json={
            "bank_code": "BCA",
            "number": "12ab-RAHASIA",
            "holder_name": "x",
            "purpose": "expense",
            "version": 1,
        },
        headers=_h(world.a.owner_token),
    )
    assert r.status_code == 400
    assert "RAHASIA" not in r.text


async def test_post_operator_idempotent_replay(client, world):
    await enable(world.a)
    h = _h(world.a.owner_token)
    body = {
        "kind": "vendor",
        "legal_name": f"PT Replay {secrets.token_hex(4)}",
        "tax_profile": {"is_pkp": False},
    }
    r1 = await client.post(f"{BASE}/operators", json=body, headers=h)
    r2 = await client.post(f"{BASE}/operators", json=body, headers=h)
    assert r1.status_code == r2.status_code == 201
    assert r1.json() == r2.json()
    listed = (await client.get(f"{BASE}/operators", headers=_h(world.a.owner_token, idem=False))).json()
    assert [o["id"] for o in listed["items"]].count(r1.json()["id"]) == 1
    r3 = await client.post(f"{BASE}/operators", json=body, headers=_h(world.a.owner_token, idem=False))
    assert r3.status_code == 428


async def test_cross_org_ids_are_404(client, world):
    await enable(world.a)
    await enable(world.b)
    hb = _h(world.b.owner_token)
    for method, path, body in (
        ("POST", f"/estates/{world.a.estate_id}/scopes", {"cluster_id": None}),
        ("POST", f"/estates/{world.a.estate_id}/activate", {"version": 1}),
        (
            "POST",
            f"/operators/{world.a.operator_id}/bank-accounts",
            {"bank_code": "BCA", "number": NUMBER, "holder_name": "x", "purpose": "expense", "version": 1},
        ),
    ):
        r = await client.request(method, BASE + path, json=body, headers=hb)
        assert r.status_code == 404, f"{method} {path}"


# --- require_estate_role --------------------------------------------------------------------------


async def _users(org_id: str) -> dict:
    from db import db

    out = {}
    async for u in db.users.find({"org_id": org_id}, {"_id": 0}):
        out.setdefault(u["role"], u)
    return out


async def _org_staff_id(org_id: str) -> str:
    return (await _users(org_id))["sales"]["id"]


def _su(u: dict) -> staff_auth.StaffUser:
    return staff_auth.StaffUser(user_id=u["id"], org_id=u["org_id"], roles=frozenset({u["role"]}), raw=u)


async def test_require_estate_role_unit(client, world, project_a):
    est = await _new_estate(client, world, project_a)
    eid = est["id"]
    users = await _users(world.a.org_id)
    owner, sales = _su(users["owner"]), _su(users["sales"])
    ctx = Ctx(org_id=world.a.org_id, actor=ActorRef(type="staff", id=owner.user_id))
    dep = deps.require_estate_role("pengelola_admin", write=False)

    async def put(**kw):
        item = setup_service.AssignmentIn(user_id=sales.user_id, roles=["pengelola_admin"], **kw)
        await tx.run_in_transaction(lambda s: setup_service.put_staff(ctx, eid, [item], session=s))

    got = await dep(eid=eid, user=owner)
    assert got.user is owner and got.estate_id == eid  # owner lolos tanpa penugasan (R10)
    with pytest.raises(errors.Forbidden):
        await dep(eid=eid, user=sales)  # tanpa penugasan

    await put()
    assert (await dep(eid=eid, user=sales)).estate_id == eid
    with pytest.raises(errors.Forbidden):
        no_overlap = deps.require_estate_role("satpam", "teknisi_kawasan", write=False)
        await no_overlap(eid=eid, user=sales)  # tanpa irisan peran
    overlap = deps.require_estate_role("satpam", "pengelola_admin", write=False)
    assert (await overlap(eid=eid, user=sales)).estate_id == eid

    today = bizdate.estate_today({"timezone": "Asia/Jakarta"})
    year = int(today[:4])
    await put(valid_until=f"{year - 1}-01-01")  # kedaluwarsa
    with pytest.raises(errors.Forbidden):
        await dep(eid=eid, user=sales)
    await put(valid_from=f"{year + 1}-01-01")  # belum berlaku
    with pytest.raises(errors.Forbidden):
        await dep(eid=eid, user=sales)
    await put(valid_from=f"{year - 1}-01-01")
    assert (await dep(eid=eid, user=sales)).estate_id == eid
    await tx.run_in_transaction(lambda s: setup_service.put_staff(ctx, eid, [], session=s))  # diakhiri
    with pytest.raises(errors.Forbidden):
        await dep(eid=eid, user=sales)

    with pytest.raises(errors.NotFound):
        await dep(eid=world.b.estate_id, user=owner)  # estate org lain
    with pytest.raises(errors.NotFound):
        await dep(eid="tidak-ada", user=owner)


async def test_disabled_estate_gives_503_before_ownership_404(client, world):
    from helpers import SYSTEM
    from platform_data import flags

    await flags.disable(world.a.org_id, SYSTEM)
    try:
        h = _h(world.a.owner_token)
        calls = (
            ("GET", f"/estates/{world.b.estate_id}/scopes", None),
            ("POST", "/estates/tidak-ada/activate", {"version": 1}),
            (
                "POST",
                f"/operators/{world.b.operator_id}/bank-accounts",
                {
                    "bank_code": "BCA",
                    "number": NUMBER,
                    "holder_name": "x",
                    "purpose": "expense",
                    "version": 1,
                },
            ),
        )
        for method, path, body in calls:
            r = await client.request(method, BASE + path, json=body, headers=h)
            assert r.status_code == 503, f"{method} {path}: {r.status_code}"
            assert r.json()["code"] == "estate_disabled"
            assert r.headers["content-type"].startswith("application/problem+json")
    finally:
        await enable(world.a)
