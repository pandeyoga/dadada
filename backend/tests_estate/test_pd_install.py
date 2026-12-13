"""Pemasangan validator + indeks, deteksi drift."""

import pymongo
import pytest
from helpers import SYSTEM
from platform_data import bizdate, collections, indexes, readiness, specs


async def test_install_then_verify_clean(schema):
    assert await indexes.verify() == [] and await indexes.install_all() == []  # idempoten


async def test_validator_rejects_stray_field_and_wrong_type(schema):
    c = collections.raw(specs.MIGRATION_RUNS)
    ok = {
        "id": "m1",
        "org_id": "o",
        "name": "x",
        "outcome": "ok",
        "detail": None,
        "ran_at": bizdate.now_utc(),
    }
    await c.insert_one(dict(ok))
    for bad in (
        {**ok, "id": "m2", "liar": 1},
        {**ok, "id": "m3", "outcome": "maybe"},
        {**ok, "id": "m4", "ran_at": "2027-01-01"},
    ):
        with pytest.raises(pymongo.errors.WriteError) as e:
            await c.insert_one(bad)
        assert e.value.code == 121


async def test_unique_index_rejects_duplicate(schema):
    c = collections.raw(specs.DOC_COUNTERS)
    doc = {
        "org_id": "o",
        "scope": "S1",
        "doc_type": "bill_ipl",
        "year": 2027,
        "value": 1,
        "updated_at": bizdate.now_utc(),
    }
    await c.insert_one({**doc, "id": "c1"})
    with pytest.raises(pymongo.errors.DuplicateKeyError):
        await c.insert_one({**doc, "id": "c2"})


async def test_missing_index_and_validator_drift_detected(schema):
    try:
        await collections.raw(specs.DQ_FINDINGS).drop_index("ix_dq_open")
        await collections.database().command({"collMod": "pd_rate_counters", "validator": {}})
        codes = {(p.code, p.collection) for p in await indexes.verify()}
        assert ("index_missing", "pd_dq_findings") in codes
        assert ("validator_mismatch", "pd_rate_counters") in codes
        assert await indexes.install_all() == [] and await indexes.verify() == []  # pulih
    finally:
        await indexes.install_all()
        readiness.invalidate()


async def test_index_option_drift_detected(schema):
    """Indeks bernama sama tetapi opsi beda -> index_mismatch (bukan drop otomatis, R5)."""
    c = collections.raw(specs.INSTANCE_FLAGS)
    try:
        await c.drop_index("uq_instance_flag")
        await c.create_index([("org_id", 1)], name="uq_instance_flag")  # tidak unik
        assert ("index_mismatch", "pd_instance_flags") in {
            (p.code, p.collection) for p in await indexes.verify()
        }
        problems = await indexes.install_all()  # create_index dengan opsi beda -> benturan nama
        assert [p.code for p in problems] == ["install_failed"]
    finally:
        await c.drop_index("uq_instance_flag")
        await indexes.install_all()
        readiness.invalidate()
    assert await indexes.verify() == []


async def test_install_failure_is_reported_not_raised(schema, monkeypatch):
    async def boom(*_a, **_k):
        raise RuntimeError("rusak")

    monkeypatch.setattr(indexes, "_install_one", boom)
    problems = await indexes.install_all([specs.MIGRATION_RUNS])
    assert [(p.code, p.collection) for p in problems] == [("install_failed", "pd_migration_runs")]
    assert SYSTEM  # helper terimpor
