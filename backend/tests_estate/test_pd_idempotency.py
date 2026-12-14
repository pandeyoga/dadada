"""Idempotency-Key: replay, lease, body beda, penyelesaian atomik dengan transaksi bisnis."""

import asyncio
from datetime import timedelta

import pytest
import pytest_asyncio
from platform_data import bizdate, collections, errors, idempotency, specs, tx
from platform_data.testing.failpoint import failpoint

PROBE = type("S", (), {"name": "pd_idem_probe"})()  # koleksi uji mentah; tes boleh, kode tidak


@pytest_asyncio.fixture(autouse=True)
async def _clean_probe():
    await collections.raw(PROBE).delete_many({})
    yield
    await collections.raw(PROBE).delete_many({})


async def effect(s):
    await collections.raw(PROBE).insert_one({"x": 1}, session=s)
    return 200, {"ok": True}


async def effects() -> int:
    return await collections.raw(PROBE).count_documents({})


async def run(key="k" * 16, body=b'{"a":1}', fn=None, route="r1"):
    return await idempotency.execute(
        org_id="o",
        actor_key="staff:u",
        route=route,
        key=key,
        body_hash=idempotency.body_hash(body),
        fn=fn or effect,
    )


async def test_missing_or_bad_key_428(schema):
    for k in (None, "", "short", "x" * 129, "bad key!"):
        with pytest.raises(errors.IdempotencyKeyRequired) as e:
            await run(key=k)
        assert e.value.status == 428


async def test_executes_once_and_replays(schema):
    first = await run(key="replay-key-01")
    again = await run(key="replay-key-01")
    assert again[2] is True and again[:2] == first[:2] and await effects() == 1
    assert idempotency.body_hash(b'{"b":2,"a":1}') == idempotency.body_hash(b'{"a":1,"b":2}')


async def test_non_json_body_hashes_raw_bytes(schema):
    import hashlib

    assert idempotency.body_hash(b"not json") == hashlib.sha256(b"not json").hexdigest()


async def test_different_body_422(schema):
    await run(key="reuse-key-001")
    with pytest.raises(errors.IdempotencyKeyReused):
        await run(key="reuse-key-001", body=b'{"a":2}')


async def test_in_progress_then_expired_lease(schema):
    b = await idempotency.begin(
        org_id="o", actor_key="staff:u", route="r1", key="lease-key-01", body_hash="h"
    )
    with pytest.raises(errors.RequestInProgress):
        await idempotency.execute(
            org_id="o", actor_key="staff:u", route="r1", key="lease-key-01", body_hash="h", fn=effect
        )
    await collections.raw(specs.IDEMPOTENCY_KEYS).update_one(
        {"id": b.record_id}, {"$set": {"lease_until": bizdate.now_utc() - timedelta(seconds=1)}}
    )
    assert (
        await idempotency.execute(
            org_id="o", actor_key="staff:u", route="r1", key="lease-key-01", body_hash="h", fn=effect
        )
    )[2] is False


async def test_failure_abandons_so_retry_runs(schema):
    async def boom(s):
        raise ValueError("x")

    with pytest.raises(ValueError):
        await run(key="abandon-key1", fn=boom)
    assert (await run(key="abandon-key1"))[2] is False


async def test_completion_is_inside_business_transaction(schema):
    with failpoint("idempotency.after_complete"), pytest.raises(errors.FailpointError):
        await run(key="atomic-key-01")
    assert await effects() == 0
    assert await collections.raw(specs.IDEMPOTENCY_KEYS).count_documents({"key": "atomic-key-01"}) == 0


async def test_concurrent_same_key_single_effect(schema):
    res = await asyncio.gather(*[run(key="race-key-0001") for _ in range(5)], return_exceptions=True)
    assert await effects() == 1
    assert all(isinstance(r, (tuple, errors.RequestInProgress)) for r in res)


async def test_complete_rejects_non_dict_body(schema):
    b = await idempotency.begin(
        org_id="o", actor_key="staff:u", route="r1", key="nondict-key1", body_hash="h"
    )

    async def cb(s):
        await idempotency.complete(s, b, 200, ["bukan", "dict"])

    with pytest.raises(TypeError, match="dict"):
        await tx.run_in_transaction(cb)
    doc = await collections.raw(specs.IDEMPOTENCY_KEYS).find_one({"id": b.record_id})
    assert doc["status"] == "in_progress"


async def test_expired_holder_cannot_complete_twice(schema):
    b = await idempotency.begin(
        org_id="o", actor_key="staff:u", route="r1", key="holder-key-01", body_hash="h"
    )
    await collections.raw(specs.IDEMPOTENCY_KEYS).update_one(
        {"id": b.record_id}, {"$set": {"lease_until": bizdate.now_utc() - timedelta(seconds=1)}}
    )
    second = await idempotency.execute(
        org_id="o", actor_key="staff:u", route="r1", key="holder-key-01", body_hash="h", fn=effect
    )
    assert second[2] is False

    async def late(s):
        await collections.raw(PROBE).insert_one({"x": "late"}, session=s)
        await idempotency.complete(s, b, 200, {"ok": True})

    with pytest.raises(errors.RequestInProgress):
        await tx.run_in_transaction(late)
    assert await effects() == 1


async def test_abandon_never_deletes_completed(schema):
    r = await run(key="abandon-done-1")
    doc = await collections.raw(specs.IDEMPOTENCY_KEYS).find_one({"key": "abandon-done-1"})
    scope = {k: doc[k] for k in ("org_id", "actor_key", "route", "key")}
    await idempotency.abandon(idempotency.Begun(doc["id"], None, scope))
    assert (await run(key="abandon-done-1"))[2] is True and r[2] is False


async def test_stale_holder_abandon_does_not_touch_taken_over_record(schema):
    kw = {"org_id": "o", "actor_key": "staff:u", "route": "r1", "key": "fence-key-001", "body_hash": "h"}
    b1 = await idempotency.begin(**kw)
    await collections.raw(specs.IDEMPOTENCY_KEYS).update_one(
        {"id": b1.record_id}, {"$set": {"lease_until": bizdate.now_utc() - timedelta(seconds=1)}}
    )
    b2 = await idempotency.begin(**kw)
    assert b2.record_id != b1.record_id
    await idempotency.abandon(b1)
    assert await collections.raw(specs.IDEMPOTENCY_KEYS).count_documents({"id": b2.record_id}) == 1

    async def live(s):
        await collections.raw(PROBE).insert_one({"x": "live"}, session=s)
        await idempotency.complete(s, b2, 200, {"ok": True})

    await tx.run_in_transaction(live)
    assert await effects() == 1


async def test_complete_and_abandon_filter_by_unique_scope(monkeypatch):
    seen: list[dict] = []

    class FakeColl:
        async def update_one(self, flt, *a, **kw):
            seen.append(flt)
            return type("R", (), {"matched_count": 1})()

        async def delete_one(self, flt, *a, **kw):
            seen.append(flt)

    monkeypatch.setattr(idempotency, "_coll", lambda: FakeColl())
    scope = {"org_id": "o", "actor_key": "staff:u", "route": "r", "key": "k-12345678"}
    b = idempotency.Begun("rid", None, scope)
    await idempotency.complete(None, b, 200, {})
    await idempotency.abandon(b)
    assert len(seen) == 2
    for flt in seen:
        assert {"org_id", "actor_key", "route", "key", "id"} <= set(flt)


def test_key_with_trailing_newline_rejected():
    import asyncio

    with pytest.raises(errors.IdempotencyKeyRequired):
        asyncio.run(
            idempotency.begin(org_id="o", actor_key="a", route="r", key="abcdefgh\n", body_hash="h")
        )


def test_body_hash_deep_json_falls_back_to_raw():
    body = b"[" * 5000
    assert idempotency.body_hash(body) == __import__("hashlib").sha256(body).hexdigest()
