"""Rute manager v1 dan koleksi `estates` (contoh pertama)."""

import pymongo.errors
import pytest
from estate.identity import service
from estate.identity.models import ESTATES, Estate
from helpers import SYSTEM, auth, enable, key
from platform_data import collections, errors, flags, indexes, readiness, tx
from platform_data.repo import Ctx
from platform_data.schema import ActorRef

ENABLE = "/api/manager/v1/instance/estate-enable"
DISABLE = "/api/manager/v1/instance/estate-disable"


async def test_enable_requires_owner(client, world):
    r = await client.post(ENABLE, headers={**auth(world.a.staff_token), "Idempotency-Key": key()})
    assert r.status_code == 403
    assert r.headers["content-type"].startswith("application/problem+json")
    assert r.json()["code"] == "forbidden"


async def test_enable_requires_key_and_replays(client, world):
    h = auth(world.a.owner_token)
    assert (await client.post(ENABLE, headers=h)).json()["code"] == "idempotency_key_required"
    k = key()
    r1 = await client.post(ENABLE, headers={**h, "Idempotency-Key": k})
    r2 = await client.post(ENABLE, headers={**h, "Idempotency-Key": k})
    assert r1.status_code == r2.status_code == 200
    assert r1.json() == r2.json() and r1.json()["estate_enabled"] is True


async def test_enable_refused_when_not_ready(client, world, monkeypatch):
    async def red(**_):
        return readiness.Readiness(False, True, [indexes.Problem("index_missing", "x", "")], [])

    monkeypatch.setattr(readiness, "check", red)
    await flags.disable(world.b.org_id, SYSTEM)
    r = await client.post(ENABLE, headers={**auth(world.b.owner_token), "Idempotency-Key": key()})
    assert r.status_code == 503 and r.json()["code"] == "estate_not_ready"
    assert not await flags.is_enabled(world.b.org_id)
    monkeypatch.undo()
    await enable(world.b)


async def test_disable_without_key_even_when_not_ready(client, world, monkeypatch):
    monkeypatch.setattr(tx, "_AVAILABLE", False)
    r = await client.post(DISABLE, headers=auth(world.b.owner_token))
    assert r.status_code == 200 and r.json() == {"estate_enabled": False}
    monkeypatch.undo()
    await enable(world.b)


async def test_get_estate_dto_disabled_and_cross_org(client, world):
    await enable(world.a)
    await enable(world.b)
    url = f"/api/manager/v1/estates/{world.a.estate_id}"
    r = await client.get(url, headers=auth(world.a.owner_token))
    assert r.status_code == 200
    assert set(r.json()) == {
        "id",
        "code",
        "name",
        "kind",
        "timezone",
        "status",
        "go_live_period",
        "project_id",
        "version",
        "escalation_contacts",
        "settings",
    }
    cross = await client.get(url, headers=auth(world.b.owner_token))
    assert cross.status_code == 404 and cross.json()["code"] == "not_found"
    await flags.disable(world.a.org_id, SYSTEM)
    r = await client.get(url, headers=auth(world.a.owner_token))
    assert r.status_code == 503 and r.json()["code"] == "estate_disabled"
    await enable(world.a)


async def test_create_estate_rules(world):
    ctx = Ctx(org_id=world.a.org_id, actor=ActorRef(type="staff", id="u"))
    with pytest.raises(errors.NotFound):
        await tx.run_in_transaction(
            lambda s: service.create_estate(
                ctx, Estate(project_id="tidak-ada", code="ZZ1", name="x", kind="perumahan"), session=s
            )
        )
    with pytest.raises(errors.Duplicate):
        await tx.run_in_transaction(
            lambda s: service.create_estate(
                ctx,
                Estate(project_id=world.a.project_id, code="ZZ2", name="x", kind="perumahan"),
                session=s,
            )
        )


async def test_estates_validator_rejects_stray_field(world):  # bukti F1 §12.3
    doc = await collections.raw(ESTATES).find_one({"id": world.a.estate_id})
    doc.pop("_id")
    doc.update(id="liar-1", code="LIAR1", project_id="p-liar", liar=True)
    with pytest.raises(pymongo.errors.WriteError):
        await collections.raw(ESTATES).insert_one(doc)


async def test_create_estate_rejects_non_initial_status(world):
    ctx = Ctx(org_id=world.a.org_id, actor=ActorRef(type="staff", id="u"))
    for st in ("active", "archived"):
        data = Estate(project_id=world.a.project_id, code="ZZ3", name="x", kind="perumahan", status=st)
        with pytest.raises(errors.IllegalTransition):
            await tx.run_in_transaction(lambda s, d=data: service.create_estate(ctx, d, session=s))
    assert await collections.raw(ESTATES).count_documents({"org_id": world.a.org_id, "code": "ZZ3"}) == 0
