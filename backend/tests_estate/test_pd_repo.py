"""TenantRepo: scope otomatis, tulis wajib transaksi, patch CAS."""

import dataclasses
import uuid
from dataclasses import replace

import pytest
from platform_data import collections, errors, repo, specs, tx
from platform_data.testing.specs import ProbeModel
from pydantic import BaseModel, ConfigDict


class OtherModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


async def _ins(r, **kw):
    return await tx.run_in_transaction(lambda s: r.insert(ProbeModel(**kw), session=s))


async def test_scope_required(probe, ctx_a):
    with pytest.raises(errors.ScopeError):
        repo.scoped(probe, dataclasses.replace(ctx_a, org_id=""))
    with pytest.raises(errors.ScopeError):
        repo.scoped(probe, ctx_a)  # estate_scoped tanpa estate_id
    with pytest.raises(errors.UnknownCollection):
        repo.scoped("tidak_ada", ctx_a)


async def test_get_and_find_never_cross_org(probe, ctx_a, ctx_b):
    ra, rb = (
        repo.scoped(probe, replace(ctx_a, estate_id="e1")),
        repo.scoped(probe, replace(ctx_b, estate_id="e1")),
    )
    a = await _ins(ra, name="A")
    await _ins(rb, name="B")
    assert await rb.get(a["id"]) is None
    assert [d["name"] for d in await ra.find({"org_id": ctx_b.org_id})] == []
    got = await ra.find({"$or": [{"org_id": ctx_b.org_id}, {"name": {"$exists": True}}]})
    assert [d["name"] for d in got] == ["A"]
    assert await ra.count() == 1


async def test_never_cross_estate(probe, ctx_a):
    r1, r2 = (
        repo.scoped(probe, replace(ctx_a, estate_id="e1")),
        repo.scoped(probe, replace(ctx_a, estate_id="e2")),
    )
    d = await _ins(r1, name="E1")
    assert await r2.get(d["id"]) is None and await r2.find() == [] and await r2.count() == 0
    with pytest.raises(errors.NotFound):
        await tx.run_in_transaction(lambda s: r2.patch(d["id"], {"note": "x"}, expected_version=1, session=s))
    assert (await r1.get(d["id"]))["version"] == 1


async def test_insert_fills_base_fields(probe, ctx_a):
    d = await _ins(repo.scoped(probe, replace(ctx_a, estate_id="e1")), name="X")
    assert uuid.UUID(d["id"]).version == 4 and d["version"] == 1 and d["org_id"] == ctx_a.org_id
    assert d["created_by"] == {"type": "staff", "id": "u-a"} and d["history"] == [] and "_id" not in d
    got = await repo.scoped(probe, replace(ctx_a, estate_id="e1")).get(d["id"])
    assert got["created_at"].tzinfo is not None


async def test_writes_require_transaction_and_model_type(probe, ctx_a):
    r = repo.scoped(probe, replace(ctx_a, estate_id="e1"))
    with pytest.raises(errors.TxRequired):
        await r.insert(ProbeModel(name="n"), session=None)
    async with await collections.client().start_session() as s:
        with pytest.raises(errors.TxRequired):
            await r.insert(ProbeModel(name="n"), session=s)
        with pytest.raises(errors.TxRequired):
            await r.patch("x", {"note": "n"}, expected_version=1, session=s)
    with pytest.raises(TypeError):
        await tx.run_in_transaction(lambda s: r.insert(OtherModel(), session=s))


async def test_patch_rules(probe, ctx_a):
    r = repo.scoped(probe, replace(ctx_a, estate_id="e1"))
    d = await _ins(r, name="P")

    def run(f, v):
        return tx.run_in_transaction(lambda s: r.patch(d["id"], f, expected_version=v, session=s))

    with pytest.raises(ValueError):
        await run({"status": "open"}, 1)
    with pytest.raises(ValueError):
        await run({"version": 5}, 1)
    assert (await run({"note": "ok"}, 1))["version"] == 2
    with pytest.raises(errors.StateConflict):
        await run({"note": "x"}, 1)
    with pytest.raises(errors.NotFound):
        await tx.run_in_transaction(lambda s: r.patch("nope", {"note": "x"}, expected_version=1, session=s))


async def test_duplicate_business_key(probe, ctx_a):
    r = repo.scoped(probe, replace(ctx_a, estate_id="e1"))
    await _ins(r, name="dup")
    with pytest.raises(errors.Duplicate):
        await _ins(r, name="dup")


async def test_patch_into_duplicate_raises(probe, ctx_a):
    r = repo.scoped(probe, replace(ctx_a, estate_id="e1"))
    await _ins(r, name="first")
    second = await _ins(r, name="second")
    with pytest.raises(errors.Duplicate):
        await tx.run_in_transaction(
            lambda s: r.patch(second["id"], {"name": "first"}, expected_version=second["version"], session=s)
        )


async def test_find_limit_bounds(probe, ctx_a):
    r = repo.scoped(probe, replace(ctx_a, estate_id="e1"))
    for bad in (0, 101):
        with pytest.raises(ValueError):
            await r.find(limit=bad)


async def test_insert_rejects_non_initial_status(probe, ctx_a):
    r = repo.scoped(probe, replace(ctx_a, estate_id="e1"))
    with pytest.raises(errors.IllegalTransition):
        await _ins(r, name="S", status="closed")
    assert (await _ins(r, name="S2", status="draft"))["status"] == "draft"


def test_scoped_rejects_non_string_estate_id(probe, ctx_a):
    with pytest.raises(errors.ScopeError):
        repo.scoped(probe, replace(ctx_a, estate_id={"$ne": None}))
    with pytest.raises(errors.ScopeError):
        repo.scoped(probe, replace(ctx_a, estate_id=""))


def test_scoped_rejects_non_actorref(probe, ctx_a):
    with pytest.raises(errors.ScopeError):
        repo.scoped(probe, replace(ctx_a, actor={"type": "staff", "id": "u"}))


def test_scoped_rejects_spec_without_base_fields(probe, ctx_a):
    with pytest.raises(errors.ScopeError):
        repo.scoped(specs.IDEMPOTENCY_KEYS, ctx_a)


async def test_find_rejects_server_side_js(probe, ctx_a):
    r = repo.scoped(probe, replace(ctx_a, estate_id="e1"))
    with pytest.raises(ValueError, match="where"):
        await r.find({"$where": "1"})
    with pytest.raises(ValueError, match="where"):
        await r.find({"$or": [{"name": "x"}, {"$where": "1"}]})
    with pytest.raises(ValueError, match="function"):
        await r.count({"$expr": {"$function": {"body": "x", "args": [], "lang": "js"}}})


async def test_repo_errors_keep_collection_in_context_not_extra(probe, ctx_a):
    r = repo.scoped(probe, replace(ctx_a, estate_id="e1"))
    with pytest.raises(errors.NotFound) as ei:
        await tx.run_in_transaction(lambda s: r.patch("nope", {"note": "x"}, expected_version=1, session=s))
    assert ei.value.extra == {} and ei.value.context == {"collection": probe.name}
