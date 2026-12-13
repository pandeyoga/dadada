"""Pemeriksa invarian -> pd_dq_findings."""

import secrets

import pytest
from helpers import insert_dead_event
from platform_data import collections, invariants, specs
from platform_data.invariants import Finding


async def _ret(found):
    return list(found)


def _org():
    return f"org-dq-{secrets.token_hex(4)}"


async def test_invariants_upsert_and_resolve(schema):
    org = _org()
    found = [Finding("T-01", "warning", "x", "1", "rusak")]
    invariants.register_check("T-01")(lambda o: _ret(found))
    try:
        out = await invariants.run(org, ["T-01"])
        assert out == {"checked": ["T-01"], "open": 1, "new": 1, "resolved": 0}
        assert (await invariants.run(org, ["T-01"]))["new"] == 0
        found.clear()
        out = await invariants.run(org, ["T-01"])
        assert out["resolved"] == 1 and out["open"] == 0
        doc = await collections.raw(specs.DQ_FINDINGS).find_one({"org_id": org, "check": "T-01"})
        assert doc["status"] == "resolved" and doc["resolved_at"] is not None
    finally:
        invariants.unregister_check("T-01")


async def test_inserted_finding_passes_strict_validator(schema):
    org = _org()
    invariants.register_check("T-02")(lambda o: _ret([Finding("T-02", "critical", "unit", "u1", "x" * 3000)]))
    try:
        await invariants.run(org, ["T-02"])
        doc = await collections.raw(specs.DQ_FINDINGS).find_one({"org_id": org, "check": "T-02"})
        doc.pop("_id")
        specs.DQ_FINDINGS.model.model_validate(doc, strict=True)
        assert len(doc["detail"]) == 2000 and doc["entity_key"] == "unit:u1"
    finally:
        invariants.unregister_check("T-02")


async def test_resolved_finding_reopens(schema):
    org = _org()
    found = [Finding("T-03", "warning", "x", "1", "rusak")]
    invariants.register_check("T-03")(lambda o: _ret(found))
    try:
        await invariants.run(org, ["T-03"])
        coll = collections.raw(specs.DQ_FINDINGS)
        first = (await coll.find_one({"org_id": org, "check": "T-03"}))["first_seen_at"]
        saved = list(found)
        found.clear()
        await invariants.run(org, ["T-03"])
        found.extend(saved)
        await invariants.run(org, ["T-03"])
        doc = await coll.find_one({"org_id": org, "check": "T-03"})
        assert doc["status"] == "open" and doc["resolved_at"] is None
        assert doc["first_seen_at"] == first
    finally:
        invariants.unregister_check("T-03")


async def test_failing_check_warns_and_keeps_old_findings(schema):
    org = _org()
    state = {"fail": False}

    async def chk(o):
        if state["fail"]:
            raise RuntimeError("boom")
        return [Finding("T-04", "warning", "x", "1", "rusak")]

    invariants.register_check("T-04")(chk)
    try:
        await invariants.run(org, ["T-04"])
        state["fail"] = True
        out = await invariants.run(org, ["T-04"])
        assert out["resolved"] == 0
        coll = collections.raw(specs.DQ_FINDINGS)
        old = await coll.find_one({"org_id": org, "check": "T-04", "entity_key": "x:1"})
        assert old["status"] == "open"
        warn = await coll.find_one({"org_id": org, "check": "T-04", "entity_key": "check:T-04"})
        assert warn["status"] == "open" and warn["detail"].startswith("pemeriksa gagal:")
    finally:
        invariants.unregister_check("T-04")


async def test_register_duplicate_and_unregister():
    invariants.register_check("T-05")(lambda o: _ret([]))
    try:
        with pytest.raises(ValueError):
            invariants.register_check("T-05")(lambda o: _ret([]))
    finally:
        invariants.unregister_check("T-05")
    invariants.unregister_check("T-05")


async def test_pd01_reports_dead_events(schema):
    org = _org()
    ev = await insert_dead_event(org)
    out = await invariants.run(org, ["PD-01"])
    assert out["open"] == 1 and out["new"] == 1
    doc = await collections.raw(specs.DQ_FINDINGS).find_one({"org_id": org, "check": "PD-01"})
    assert (
        doc["entity_type"] == "outbox_event" and doc["entity_id"] == ev["id"] and doc["severity"] == "warning"
    )
    assert "uji.topik" in doc["detail"]
