"""Flag estate.enabled per org."""

import pytest
from helpers import STAFF, SYSTEM
from platform_data import collections, errors, flags, indexes, readiness, specs, tx


async def test_flags_lifecycle(schema, monkeypatch):
    assert await flags.is_enabled("org-f") is False
    await tx.run_in_transaction(lambda s: flags.enable("org-f", STAFF, session=s))
    assert await flags.is_enabled("org-f") and "org-f" in await flags.enabled_orgs()
    monkeypatch.setattr(tx, "_AVAILABLE", False)
    assert (await flags.disable("org-f", STAFF))["estate"]["enabled"] is False  # tanpa transaksi


async def test_enable_refused_when_not_ready(schema, monkeypatch):
    async def red(**_):
        return readiness.Readiness(False, True, [indexes.Problem("index_missing", "x", "")], [])

    monkeypatch.setattr(readiness, "check", red)
    with pytest.raises(errors.EstateNotReady):
        await tx.run_in_transaction(lambda s: flags.enable("org-g", STAFF, session=s))


async def test_disable_first_write_creates_valid_doc(schema):
    await flags.disable("org-first", SYSTEM)
    doc = await collections.raw(specs.INSTANCE_FLAGS).find_one({"id": "org-first"})
    assert doc["id"] == "org-first" and doc["org_id"] == "org-first"
    assert doc["estate"]["enabled"] is False
    assert doc["estate"]["disabled_by"] == {"type": "system", "id": "uji"}
    assert doc["estate"]["disabled_at"] is not None and doc["updated_at"] is not None


async def test_enable_first_write_and_audit_fields_coexist(schema):
    await tx.run_in_transaction(lambda s: flags.enable("org-en1", STAFF, session=s))
    await flags.disable("org-en1", SYSTEM)
    est = (await collections.raw(specs.INSTANCE_FLAGS).find_one({"id": "org-en1"}))["estate"]
    assert est["enabled"] is False
    assert est["enabled_by"]["id"] == "u-a" and est["disabled_by"]["id"] == "uji"


async def test_enable_requires_transaction(schema):
    with pytest.raises(errors.TxRequired):
        await flags.enable("org-x", STAFF, session=None)


async def test_enable_again_keeps_enabled_at_until_disabled(schema):
    """`enable` ulang saat menyala tidak memindahkan `enabled_at` (klasifikasi R12 tetap). Setelah `disable`,
    `enable` berikutnya mencatat waktu baru: BAST yang terlewat selama mati menjadi *backfill* (batch)."""
    first = await tx.run_in_transaction(lambda s: flags.enable("org-en2", STAFF, session=s))
    again = await tx.run_in_transaction(lambda s: flags.enable("org-en2", SYSTEM, session=s))
    assert again["estate"]["enabled_at"] == first["estate"]["enabled_at"]
    assert again["estate"]["enabled_by"] == first["estate"]["enabled_by"]
    assert (await flags.get("org-en2"))["enabled_at"] == first["estate"]["enabled_at"]

    await flags.disable("org-en2", SYSTEM)
    later = await tx.run_in_transaction(lambda s: flags.enable("org-en2", SYSTEM, session=s))
    assert later["estate"]["enabled"] is True
    assert later["estate"]["enabled_at"] > first["estate"]["enabled_at"]
    assert later["estate"]["enabled_by"] == SYSTEM.model_dump()
