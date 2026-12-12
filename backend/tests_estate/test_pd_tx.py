"""Transaksi, retry transien, dan failpoint (Review Focus 2)."""

import pymongo.errors
import pytest
from platform_data import collections, errors, failpoints, tx
from platform_data.testing.failpoint import fail_command, failpoint

PROBE = type("S", (), {"name": "pd_tx_probe"})()  # koleksi uji mentah; tes boleh, kode tidak


async def _count():
    return await collections.raw(PROBE).count_documents({})


async def test_detect_true_on_replica_set():
    assert await tx.detect() is True and tx.available()


async def test_commit_persists():
    await collections.raw(PROBE).delete_many({})

    async def fn(s):
        await collections.raw(PROBE).insert_many([{"i": 1}, {"i": 2}], session=s)
        return "ok"

    assert await tx.run_in_transaction(fn) == "ok" and await _count() == 2


async def test_exception_aborts_all():
    await collections.raw(PROBE).delete_many({})

    async def fn(s):
        await collections.raw(PROBE).insert_one({"i": 1}, session=s)
        raise ValueError("x")

    with pytest.raises(ValueError):
        await tx.run_in_transaction(fn)
    assert await _count() == 0


async def test_transient_error_is_retried():  # Review Focus 2
    await collections.raw(PROBE).delete_many({})
    calls = []

    async def fn(s):
        calls.append(1)
        await collections.raw(PROBE).insert_many([{"i": 1}, {"i": 2}], session=s)

    async with fail_command(["insert"], error_code=112, labels=["TransientTransactionError"], times=1):
        await tx.run_in_transaction(fn)
    assert len(calls) == 2 and await _count() == 2


async def test_non_transient_error_leaves_nothing():  # Review Focus 2
    await collections.raw(PROBE).delete_many({})

    async def fn(s):
        await collections.raw(PROBE).insert_one({"i": 1}, session=s)
        await collections.raw(PROBE).insert_one({"i": 2}, session=s)

    async with fail_command(["insert"], error_code=2, skip=1):
        with pytest.raises(pymongo.errors.OperationFailure):
            await tx.run_in_transaction(fn)
    assert await _count() == 0


async def test_unavailable_raises_replica_set_required(monkeypatch):
    monkeypatch.setattr(tx, "_AVAILABLE", False)
    with pytest.raises(errors.ReplicaSetRequired) as e:
        await tx.run_in_transaction(lambda s: None)
    assert e.value.status == 503 and e.value.code == "replica_set_required"


async def test_on_commit_runs_after_commit_only():
    seen = []

    async def ok(s):
        tx.on_commit(s, lambda: seen.append("ok"))

    async def bad(s):
        tx.on_commit(s, lambda: seen.append("bad"))
        raise ValueError

    await tx.run_in_transaction(ok)
    with pytest.raises(ValueError):
        await tx.run_in_transaction(bad)
    assert seen == ["ok"]


def test_failpoint_only_when_active():
    failpoints.hit("a")
    with failpoint("a"), pytest.raises(errors.FailpointError):
        failpoints.hit("a")
    failpoints.hit("a")


async def test_on_commit_not_duplicated_by_retry():
    await collections.raw(PROBE).delete_many({})
    seen, calls = [], []

    async def fn(s):
        calls.append(1)
        n = len(calls)
        tx.on_commit(s, lambda: seen.append(n))
        await collections.raw(PROBE).insert_one({"i": 1}, session=s)

    async with fail_command(["insert"], error_code=112, labels=["TransientTransactionError"], times=1):
        await tx.run_in_transaction(fn)
    assert len(calls) == 2 and seen == [2]
