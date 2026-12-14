"""Kesiapan + gerbang tulis/baca (bukti F1 §12.3)."""

import pytest
from helpers import SYSTEM, insert_finding, insert_outbox
from platform_data import collections, errors, flags, indexes, readiness, registry, specs, tx


async def test_ready_red_on_missing_index_blocks_writes_only(schema):  # bukti F1 §12.3
    try:
        await flags.disable("org-r", SYSTEM)
        await collections.raw(specs.DQ_FINDINGS).drop_index("ix_dq_open")
        readiness.invalidate()
        r = await readiness.check(force=True)
        assert r.ready is False and r.problems[0].code == "index_missing"
        with pytest.raises(errors.EstateNotReady):
            await readiness.write_gate("org-r")
        with pytest.raises(errors.EstateDisabled):
            await readiness.read_gate("org-r")
    finally:
        await indexes.install_all()
        readiness.invalidate()


async def test_no_replica_set_is_red(schema, monkeypatch):
    async def no():
        return False

    monkeypatch.setattr(tx, "detect", no)
    readiness.invalidate()
    r = await readiness.check(force=True)
    assert not r.ready and {p.code for p in r.problems} == {"replica_set_required"}
    with pytest.raises(errors.ReplicaSetRequired):
        await readiness.write_gate("org-r")


async def test_warnings_do_not_block(schema):
    await insert_outbox(status="dead")
    await insert_finding(status="open")
    readiness.invalidate()
    r = await readiness.check(force=True)
    assert r.ready is True and {w["code"] for w in r.warnings} >= {"outbox_dead", "dq_open"}


async def test_outbox_lag_warning(schema):
    from datetime import timedelta

    from platform_data.bizdate import now_utc

    doc = await insert_outbox(status="pending", available_at=now_utc() - timedelta(seconds=300))
    try:
        r = await readiness.check(force=True)
        lag = [w for w in r.warnings if w["code"] == "outbox_lag_seconds"]
        assert r.ready and lag and lag[0]["value"] >= 300
    finally:
        await collections.raw(specs.OUTBOX_EVENTS).delete_one({"id": doc["id"]})


async def test_write_gate_requires_enabled_unless_waived(schema):
    with pytest.raises(errors.EstateDisabled):
        await readiness.write_gate("org-never-enabled")
    await readiness.write_gate("org-never-enabled", require_enabled=False)


async def test_check_failed_never_raises(schema, monkeypatch):
    def boom():
        raise RuntimeError("registry rusak")

    monkeypatch.setattr(registry, "load_all", boom)
    r = await readiness.check(force=True)
    assert r.ready is False and "check_failed" in {p.code for p in r.problems}


async def test_check_cache_force_and_invalidate(schema, monkeypatch):
    calls = 0
    real = indexes.verify

    async def counting(*a, **k):
        nonlocal calls
        calls += 1
        return await real(*a, **k)

    monkeypatch.setattr(indexes, "verify", counting)
    readiness.invalidate()
    await readiness.check()
    await readiness.check()
    assert calls == 1  # panggilan kedua dari cache
    await readiness.check(force=True)
    assert calls == 2  # force menghitung ulang
    readiness.invalidate()
    await readiness.check()
    assert calls == 3  # invalidate menghitung ulang


async def test_read_gate_ignores_readiness_but_write_gate_does_not(schema):
    from helpers import STAFF
    from platform_data import tx as _tx

    org = "org-r7-enabled"
    await _tx.run_in_transaction(lambda s: flags.enable(org, STAFF, session=s))
    try:
        await collections.raw(specs.DQ_FINDINGS).drop_index("ix_dq_open")
        readiness.invalidate()
        assert (await readiness.check(force=True)).ready is False
        await readiness.read_gate(org)  # tidak melempar walau merah
        with pytest.raises(errors.EstateNotReady):
            await readiness.write_gate(org)
    finally:
        await indexes.install_all()
        readiness.invalidate()


async def test_config_missing_is_warning_not_problem(schema, monkeypatch):
    monkeypatch.setenv("APP_TOKEN_SECRET", "")
    r = await readiness.check(force=True)
    assert r.ready is True
    assert {"code": "config_missing", "value": 1} in r.warnings
    monkeypatch.setenv("ESTATE_FIELD_KEY", "bukan-kunci")
    r = await readiness.check(force=True)
    assert {"code": "config_missing", "value": 2} in r.warnings
