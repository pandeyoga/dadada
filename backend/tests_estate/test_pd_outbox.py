"""Outbox: publish transaksional, dispatcher lease/backoff/dead, konsumsi sekali-efek."""

import asyncio
from datetime import timedelta

import pytest
import pytest_asyncio
from helpers import STAFF, insert_dead_event, was_processed
from platform_data import bizdate, collections, errors, flags, outbox, readiness, specs, tx

PROBE = type("S", (), {"name": "pd_outbox_probe"})()
EV = specs.OUTBOX_EVENTS


@pytest_asyncio.fixture(autouse=True)
async def _clean_probe():
    await collections.raw(PROBE).delete_many({})
    yield
    await collections.raw(PROBE).delete_many({})


async def counter(name: str) -> int:
    d = await collections.raw(PROBE).find_one({"_id": name})
    return d["n"] if d else 0


@pytest.fixture
def counting_handlers():
    for name in ("h1", "h2"):

        async def h(event, s, _n=name):
            await collections.raw(PROBE).update_one({"_id": _n}, {"$inc": {"n": 1}}, upsert=True, session=s)

        outbox.handler("t.count", name)(h)
    yield
    for name in ("h1", "h2"):
        outbox.unregister_handler("t.count", name)


@pytest.fixture
def failing_handler():
    async def h(event, s):
        raise RuntimeError("handler gagal")

    outbox.handler("t.fail", "hf")(h)
    yield
    outbox.unregister_handler("t.fail", "hf")


async def pub(dedup, topic="t.test", org="org-o"):
    return await tx.run_in_transaction(
        lambda s: outbox.publish(
            s,
            org_id=org,
            topic=topic,
            aggregate={"type": "probe", "id": "p1"},
            payload={"n": 1},
            dedup_key=dedup,
        )
    )


def key(dedup, org="org-o"):
    return outbox.stored_dedup_key(org, dedup)


async def get(dedup, org="org-o"):
    return await collections.raw(EV).find_one({"dedup_key": key(dedup, org)})


async def make_due(dedup):
    await collections.raw(EV).update_one(
        {"dedup_key": key(dedup)}, {"$set": {"available_at": bizdate.now_utc(), "lease_until": None}}
    )


async def _pub_then_fail(s, dedup):
    await outbox.publish(
        s, org_id="org-o", topic="t", aggregate={"type": "x", "id": "1"}, payload={}, dedup_key=dedup
    )
    raise ValueError


async def test_publish_requires_tx_and_dedups(schema):
    with pytest.raises(errors.TxRequired):
        await outbox.publish(
            None, org_id="o", topic="t", aggregate={"type": "x", "id": "1"}, payload={}, dedup_key="d0"
        )
    assert await pub("d1") is True and await pub("d1") is False
    assert await collections.raw(EV).count_documents({"dedup_key": key("d1")}) == 1


async def test_same_key_in_two_orgs_both_written(schema):
    """`uq_outbox_dedup` unik global: kunci pemanggil yang sama di org lain tidak boleh tertelan."""
    assert await pub("d-x", org="org-dx-a") is True
    assert await pub("d-x", org="org-dx-b") is True
    assert await pub("d-x", org="org-dx-b") is False
    evs = await collections.raw(EV).find({"org_id": {"$in": ["org-dx-a", "org-dx-b"]}}).to_list(10)
    assert sorted((e["org_id"], e["dedup_key"]) for e in evs) == [
        ("org-dx-a", "org-dx-a:d-x"),
        ("org-dx-b", "org-dx-b:d-x"),
    ]


async def test_publish_rolls_back_with_tx(schema):
    async def fn(s):
        await outbox.publish(
            s, org_id="o", topic="t", aggregate={"type": "x", "id": "1"}, payload={}, dedup_key="d-rb"
        )
        raise ValueError

    with pytest.raises(ValueError):
        await tx.run_in_transaction(fn)
    assert await collections.raw(EV).count_documents({"dedup_key": key("d-rb", "o")}) == 0


async def test_dispatch_and_redelivery_effect_once(schema, counting_handlers):
    await pub("d2", topic="t.count")
    assert await outbox.dispatch_once() >= 1
    ev = await get("d2")
    assert ev["status"] == "done" and await counter("h1") == 1
    await collections.raw(EV).update_one(
        {"id": ev["id"]}, {"$set": {"status": "pending", "lease_until": None}}
    )
    await outbox.dispatch_once()
    assert await counter("h1") == 1
    assert (await get("d2"))["status"] == "done"


async def test_concurrent_dispatch_effect_once(schema, counting_handlers):
    await pub("d3", topic="t.count")
    await asyncio.gather(*[outbox.dispatch_once() for _ in range(5)])
    assert await counter("h1") == 1 and await counter("h2") == 1


async def test_concurrent_consumption_without_lease_effect_once(schema, counting_handlers):
    """Lease dilewati: dua dispatcher memproses event yang sama; konsumsi tetap sekali."""
    await pub("d3b", topic="t.count")
    ev = await get("d3b")
    event = {k: v for k, v in ev.items() if k != "_id"}
    h = outbox._HANDLERS["t.count"]["h1"]
    await asyncio.gather(*[outbox._consume(event, "h1", h) for _ in range(5)])
    assert await counter("h1") == 1
    assert await collections.raw(specs.EVENT_CONSUMPTIONS).count_documents({"event_id": ev["id"]}) == 1


def test_backoff_schedule():
    assert [outbox.backoff_seconds(n) for n in (1, 2, 3, 4, 10, 11, 20)] == [5, 10, 20, 40, 2560, 3600, 3600]


async def test_failure_backoff_then_dead(schema, failing_handler):
    await pub("d4", topic="t.fail")
    for n in range(1, 11):
        await make_due("d4")
        await outbox.dispatch_once()
        ev = await get("d4")
        assert ev["attempts"] == n
        if n < 10:
            assert ev["status"] == "pending" and ev["lease_until"] is None
            assert ev["available_at"] > bizdate.now_utc()
    assert ev["status"] == "dead" and "gagal" in ev["last_error"]
    assert await outbox.retry_dead("org-o", ev["id"]) is True
    back = await get("d4")
    assert back["status"] == "pending" and back["attempts"] == 0
    assert await outbox.retry_dead("org-o", ev["id"]) is False
    assert await outbox.retry_dead("org-lain", ev["id"]) is False


async def test_last_error_truncated_on_retry_and_dead(schema):
    async def h(event, s):
        raise RuntimeError("x" * 5000)

    outbox.handler("t.long", "hl")(h)
    try:
        await pub("d4b", topic="t.long")
        await make_due("d4b")
        await outbox.dispatch_once()
        ev = await get("d4b")
        assert ev["status"] == "pending" and 0 < len(ev["last_error"]) <= 2000
        await collections.raw(EV).update_one({"dedup_key": key("d4b")}, {"$set": {"attempts": 9}})
        await make_due("d4b")
        await outbox.dispatch_once()
        ev = await get("d4b")
        assert ev["status"] == "dead" and 0 < len(ev["last_error"]) <= 2000
    finally:
        outbox.unregister_handler("t.long", "hl")


async def test_stale_dispatcher_cannot_overwrite_newer_claim(schema):
    await pub("d4c")
    await make_due("d4c")
    claimed = None
    for _ in range(100):
        c = await outbox._claim_one(["org-o"])
        if c is None:
            break
        if c["dedup_key"] == key("d4c"):
            claimed = c
            break
    assert claimed is not None
    newer = bizdate.now_utc() + timedelta(seconds=90)
    await collections.raw(EV).update_one({"id": claimed["id"]}, {"$set": {"lease_until": newer}})
    before = await get("d4c")
    assert await outbox._settle(claimed, {"status": "done", "done_at": bizdate.now_utc()}) is False
    assert await get("d4c") == before


async def test_dead_event_does_not_block_routes(schema, failing_handler, counting_handlers):
    await insert_dead_event("org-o")
    readiness.invalidate()
    await tx.run_in_transaction(lambda s: flags.enable("org-o", STAFF, session=s))
    assert (await readiness.check(force=True)).ready is True
    await readiness.write_gate("org-o")
    assert await pub("d5", topic="t.count") is True and await outbox.dispatch_once() >= 1


async def test_wake_after_commit_only(schema):
    calls = []
    outbox.set_waker(lambda: calls.append(1))
    try:
        await pub("d6")
        with pytest.raises(ValueError):
            await tx.run_in_transaction(lambda s: _pub_then_fail(s, "d7"))
        assert calls == [1]
    finally:
        outbox.set_waker(None)


async def test_wake_never_raises():
    def boom():
        raise RuntimeError("x")

    outbox.set_waker(boom)
    try:
        outbox.wake()
    finally:
        outbox.set_waker(None)
    outbox.wake()


async def test_active_lease_not_reclaimed(schema):
    await pub("d8", org="org-lease")
    await collections.raw(EV).update_one(
        {"dedup_key": key("d8", "org-lease")},
        {"$set": {"lease_until": bizdate.now_utc() + timedelta(seconds=30)}},
    )
    assert await outbox.dispatch_once(org_ids=["org-lease"]) == 0
    assert not await was_processed(key("d8", "org-lease"))


async def test_handler_registry_rules():
    async def h(e, s):
        return None

    outbox.handler("t.reg", "a")(h)
    try:
        with pytest.raises(ValueError):
            outbox.handler("t.reg", "a")(h)
    finally:
        outbox.unregister_handler("t.reg", "a")
    outbox.unregister_handler("t.reg", "a")
    outbox.unregister_handler("t.none", "zzz")


async def test_handler_receives_event_without_mongo_id(schema):
    seen = []

    async def h(event, s):
        seen.append(event)

    outbox.handler("t.seen", "hs")(h)
    try:
        await pub("d9", topic="t.seen", org="org-seen")
        await outbox.dispatch_once(org_ids=["org-seen"])
    finally:
        outbox.unregister_handler("t.seen", "hs")
    assert len(seen) == 1 and "_id" not in seen[0] and seen[0]["dedup_key"] == "org-seen:d9"


async def test_stats_scoped(schema):
    await pub("d10", org="org-stats")
    s = await outbox.stats("org-stats")
    assert s["pending"] == 1 and s["dead"] == 0 and s["oldest_pending_age_seconds"] >= 0
    assert (await outbox.stats("org-stats-none"))["oldest_pending_age_seconds"] is None


async def test_handler_duplicate_key_is_failure_not_success(schema):
    async def h(event, s):
        await collections.raw(PROBE).update_one({"_id": "dk"}, {"$inc": {"n": 1}}, upsert=True, session=s)
        await collections.raw(PROBE).insert_one({"_id": "dup"}, session=s)
        await collections.raw(PROBE).insert_one({"_id": "dup"}, session=s)

    outbox.handler("t.dupk", "hd")(h)
    try:
        await pub("d11", topic="t.dupk", org="org-dupk")
        await outbox.dispatch_once(org_ids=["org-dupk"])
        ev = await get("d11", org="org-dupk")
        assert ev["status"] == "pending" and ev["last_error"]
        assert await collections.raw(specs.EVENT_CONSUMPTIONS).count_documents({"event_id": ev["id"]}) == 0
        assert await counter("dk") == 0
    finally:
        outbox.unregister_handler("t.dupk", "hd")


async def test_publish_standalone_upsert_once(schema):
    kw = {
        "org_id": "o-sa",
        "topic": "t.standalone",
        "aggregate": {"type": "x", "id": "1"},
        "payload": {"a": 1},
        "dedup_key": "sa-key-1",
    }
    assert await outbox.publish_standalone(**kw) is True
    assert await outbox.publish_standalone(**kw) is False
    docs = await collections.raw(specs.OUTBOX_EVENTS).find({"dedup_key": "o-sa:sa-key-1"}).to_list(5)
    assert len(docs) == 1 and docs[0]["status"] == "pending"
