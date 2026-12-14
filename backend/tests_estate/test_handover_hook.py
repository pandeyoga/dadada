"""Perubahan legacy #2: hook BAST tanpa transaksi (estate menyala untuk org A)."""

from __future__ import annotations

import asyncio
import secrets
import time
from datetime import UTC, datetime

import handover_engine as he
import pytest
import pytest_asyncio
from estate import public_api
from estate_world import make_bast_unit
from platform_data import outbox

REASON = "uji otomatis F2"


@pytest_asyncio.fixture
async def bast_unit(world):
    import indexes

    assert await indexes.ensure_handover_issued_unique()
    return await make_bast_unit(world.a.org_id, world.a.project_id)


async def _events(org: str, hid: str) -> list[dict]:
    coll = outbox._events()
    return await coll.find({"org_id": org, "aggregate.id": hid}, {"_id": 0}).to_list(None)


async def _issue(org: str, unit_id: str) -> dict:
    return await he.issue(org, unit_id, "uji", override=True, override_reason=REASON)


async def test_issue_and_cancel_publish_events(world, bast_unit):
    org = world.a.org_id
    h = await _issue(org, bast_unit)
    evs = await _events(org, h["id"])
    assert [e["topic"] for e in evs] == ["handover.issued"]
    assert evs[0]["aggregate"] == {"type": "unit_handover", "id": h["id"]}
    assert evs[0]["payload"] == {"handover_id": h["id"], "unit_id": bast_unit, "source": "hook"}
    assert evs[0]["dedup_key"] == f"{org}:handover:{h['id']}:issued"
    await he.cancel(org, h["id"], "uji", "batal uji otomatis F2")
    evs = await _events(org, h["id"])
    assert sorted(e["topic"] for e in evs) == ["handover.cancelled", "handover.issued"]


async def test_issue_replay_does_not_duplicate_event(world, bast_unit):
    org = world.a.org_id
    h = await _issue(org, bast_unit)
    again = await _issue(org, bast_unit)
    assert again["replay"] is True and again["id"] == h["id"]
    assert len(await _events(org, h["id"])) == 1


async def test_hook_exception_never_breaks_bast(world, bast_unit, monkeypatch, caplog):
    async def boom(**_):
        raise RuntimeError("outbox rusak")

    monkeypatch.setattr(outbox, "publish_standalone", boom)
    h = await _issue(world.a.org_id, bast_unit)
    assert h["state"] == "issued"
    assert await he.active_handover(world.a.org_id, bast_unit)
    assert await _events(world.a.org_id, h["id"]) == []
    assert any(r.exc_info for r in caplog.records if r.name == "estate.public_api")


async def test_hook_timeout_bounded(world, bast_unit, monkeypatch):
    async def slow(**_):
        await asyncio.sleep(5)

    monkeypatch.setattr(outbox, "publish_standalone", slow)
    t0 = time.monotonic()
    h = await _issue(world.a.org_id, bast_unit)
    assert time.monotonic() - t0 < 3
    assert h["state"] == "issued"


async def test_hook_noop_when_estate_disabled(world):
    org = f"org-off-{secrets.token_hex(4)}"
    unit_id = await make_bast_unit(org, world.a.project_id)
    h = await _issue(org, unit_id)
    assert h["state"] == "issued"
    assert await _events(org, h["id"]) == []


async def test_cancel_is_cas(world, bast_unit):
    from db import db

    org = world.a.org_id
    h = await _issue(org, bast_unit)
    res = await asyncio.gather(
        he.cancel(org, h["id"], "uji", "batal serentak uji F2"),
        he.cancel(org, h["id"], "uji", "batal serentak uji F2"),
        return_exceptions=True,
    )
    assert sum(isinstance(r, ValueError) for r in res) == 1
    assert sum(isinstance(r, dict) and r["state"] == "cancelled" for r in res) == 1
    cancelled = [e for e in await _events(org, h["id"]) if e["topic"] == "handover.cancelled"]
    assert len(cancelled) == 1
    # Pembatal yang kalah berhenti sebelum menyentuh `units`.
    await db.units.update_one({"id": bast_unit}, {"$set": {"status": "marker"}})
    with pytest.raises(ValueError):
        await he.cancel(org, h["id"], "uji", "batal ketiga uji F2")
    assert (await db.units.find_one({"id": bast_unit}))["status"] == "marker"


async def test_duplicate_issue_race_returns_replay(world, bast_unit):
    from db import db

    org = world.a.org_id
    res = await asyncio.gather(_issue(org, bast_unit), _issue(org, bast_unit), return_exceptions=True)
    assert all(isinstance(r, dict) for r in res), res
    assert len({r["id"] for r in res}) == 1
    flt = {"org_id": org, "unit_id": bast_unit, "state": "issued"}
    assert await db.unit_handovers.count_documents(flt) == 1
    assert len(await _events(org, res[0]["id"])) == 1


async def test_duplicate_issue_insert_conflict_is_replay(world, bast_unit, monkeypatch):
    """Balapan deterministik: pemeriksaan awal lolos, insert kalah di indeks unik -> replay."""
    org = world.a.org_id
    first = await _issue(org, bast_unit)
    real = he.active_handover
    calls = {"n": 0}

    async def stale_first(o, u):
        calls["n"] += 1
        return None if calls["n"] == 1 else await real(o, u)

    monkeypatch.setattr(he, "active_handover", stale_first)
    second = await _issue(org, bast_unit)
    assert second["replay"] is True and second["id"] == first["id"]
    assert len(await _events(org, first["id"])) == 1


async def test_public_api_record_handover_event_never_raises(world, monkeypatch):
    async def boom(**_):
        raise RuntimeError("rusak")

    monkeypatch.setattr(outbox, "publish_standalone", boom)
    doc = {"id": "h1", "org_id": world.a.org_id, "unit_id": "u1"}
    assert await public_api.record_handover_event(doc, "issued") is None
    assert await public_api.record_handover_event(doc, "bogus") is None
    assert await public_api.record_handover_event({}, "issued") is None


def test_today_str_uses_jakarta_date():
    assert he.today_str(datetime(2026, 1, 31, 16, 30, tzinfo=UTC)) == "2026-01-31"  # 23:30 WIB
    assert he.today_str(datetime(2026, 1, 31, 17, 30, tzinfo=UTC)) == "2026-02-01"  # 00:30 WIB
