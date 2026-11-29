"""Tahap 2b/2c: briefing pagi & laporan mingguan memakai token penerima; penjaga anggaran deterministik + dedup."""
import json
from datetime import datetime, timedelta, timezone

import pytest

import settings_store as ss
from ai import briefing, budget, budget_guard
from ai.client import set_override
from ai.fake import FakeClaude
from core_utils import new_id
from db import db, ORG_ID
from tests_ai.helpers import user_of

NOW = lambda **kw: (datetime.now(timezone.utc) - timedelta(**kw)).isoformat()  # noqa: E731


@pytest.fixture(autouse=True)
def _reset():
    yield
    set_override(None)


async def _setting(key, value):
    await ss.set_value(f"ai.{key}", value, actor="uji", reason="uji", org_id=ORG_ID)


async def _project_with_items(name: str) -> str:
    pid = new_id()
    await db.projects.insert_one({"id": pid, "org_id": ORG_ID, "name": name, "code": "T-" + new_id()[:8], "status": "active",
                                  "members": ["pm@sipro.co.id"], "construction_progress": 50, "created_at": NOW()})

    async def item(cat, planned, entries):
        iid = new_id()
        await db.budget_items.insert_one({"id": iid, "org_id": ORG_ID, "project_id": pid, "code": cat[:3].upper(), "name": f"Item {cat}",
                                          "category": cat, "match_rule": "manual", "planned_amount": planned, "active": True, "order": 1})
        for amount, age in entries:
            await db.budget_manual_entries.insert_one({"id": new_id(), "org_id": ORG_ID, "budget_item_id": iid, "amount": amount,
                                                       "kind": "realisasi", "note": "uji", "created_by": "uji", "created_at": NOW(days=age)})
        return iid
    await item("Alpha", 1_000_000, [(1_200_000, 0)])                       # lewat RAB (+ kategori lewat RAB)
    await item("Beta", 1_000_000, [(920_000, 0)])                          # 92%, progres fisik 50%
    await item("Gamma", 100_000_000, [(8_000_000, 60), (5_000_000, 0)])    # 7 hari 5jt > 3x rata-rata mingguan 1jt (8 minggu)
    return pid


async def test_briefing_uses_recipient_token(app):
    mgr = await user_of("manager@sipro.co.id")  # sales_manager
    owner = await user_of("owner@sipro.co.id")
    assert "penagihan" in (await briefing.collect_facts(owner))
    prev = await db.permission_settings.find_one({"key": "rbac_matrix"})
    matrix = dict((prev or {}).get("matrix") or {})
    revoked = {**matrix, "finance": {**matrix.get("finance", {}), "sales_manager": []}}  # daftar kosong = pencabutan
    await db.permission_settings.update_one({"key": "rbac_matrix"}, {"$set": {"matrix": revoked}}, upsert=True)
    try:
        facts = await briefing.collect_facts(mgr)
    finally:
        if prev:
            await db.permission_settings.update_one({"key": "rbac_matrix"}, {"$set": {"matrix": matrix}})
        else:
            await db.permission_settings.delete_one({"key": "rbac_matrix"})
    assert "penagihan" not in facts and "penjualan" in facts and facts["jenis"] == "pagi"


async def test_briefing_stored_as_conversation_and_notified(app):
    owner = await user_of("owner@sipro.co.id")
    fake = FakeClaude([{"content": [{"type": "text", "text": "Ringkasan pagi dari Claude."}]}])
    set_override(fake)
    res = await briefing.run_for_user(owner, kind="pagi")
    conv = await db.ai_conversations.find_one({"id": res["conversation_id"]}, {"_id": 0})
    assert conv["owner_id"] == owner["id"] and conv["title"].startswith("Briefing pagi")
    msgs = await db.ai_messages.find({"conversation_id": conv["id"]}, {"_id": 0}).sort("seq", 1).to_list(10)
    assert msgs[0]["role"] == "user" and "penjualan" in msgs[0]["facts"]
    assert msgs[-1]["role"] == "assistant" and msgs[-1]["content"][0]["text"] == "Ringkasan pagi dari Claude."
    call = fake.calls[0]
    assert call["tools"] == [] and call["effort"] == "low" and call["model"] == "claude-opus-5-5"
    n = await db.notifications.find_one({"user_email": owner["email"], "type": "ai_briefing", "related_entity_id": conv["id"]}, {"_id": 0})
    assert n and n["link"] == f"/ai?c={conv['id']}"
    import notif_center
    assert notif_center.link_of(n) == f"/ai?c={conv['id']}"


async def test_budget_rules_and_dedup(app):
    pid = await _project_with_items("Proyek Guard")
    fake = FakeClaude([{"content": [{"type": "text", "text": json.dumps({"alerts": []})}]}])
    set_override(fake)
    first = await budget_guard.scan_project(ORG_ID, pid)
    assert sorted(a["rule"] for a in first) == ["category_over", "near_exhausted", "over_rab", "spike"]
    assert {a["severity"] for a in first if a["rule"] in ("over_rab", "category_over")} == {"tinggi"}
    assert all(a["explanation"] and a["suggestion"] for a in first)
    spike = next(a for a in first if a["rule"] == "spike")
    assert spike["numbers"]["last7"] == 5_000_000 and spike["numbers"]["weekly_avg"] == 1_000_000
    notifs = await db.notifications.count_documents({"user_email": "pm@sipro.co.id", "related_entity_id": pid})
    assert notifs >= 1
    second = await budget_guard.scan_project(ORG_ID, pid)
    assert second == [] and len(fake.calls) == 1
    assert await db.ai_budget_alerts.count_documents({"project_id": pid, "rule": {"$exists": True}}) == 4
    assert await db.notifications.count_documents({"user_email": "pm@sipro.co.id", "related_entity_id": pid}) == notifs


async def test_jobs_respect_off_and_budget_stop(app, monkeypatch):
    fake = FakeClaude([{"content": [{"type": "text", "text": "x"}]}] * 4)
    set_override(fake)
    await _project_with_items("Proyek Off")
    await db.ai_conversations.delete_many({"briefing": {"$exists": True}})
    convs = 0
    alerts = await db.ai_budget_alerts.count_documents({"rule": {"$exists": True}})
    # fitur mati (bawaan)
    assert await briefing.daily_tick() == 0 and await briefing.weekly_tick() == 0 and await budget_guard.daily_tick() == 0
    # fitur menyala tetapi anggaran AI habis
    for k in ("briefing_enabled", "weekly_report_enabled", "budget_guard_enabled"):
        await _setting(k, True)

    async def stop(org_id=ORG_ID):
        return {"state": "stop", "spent_idr": 1, "limit_idr": 1, "pct": 100.0}
    monkeypatch.setattr(budget, "budget_state", stop)
    try:
        assert await briefing.daily_tick() == 0 and await briefing.weekly_tick() == 0 and await budget_guard.daily_tick() == 0
        assert fake.calls == []
        assert await db.ai_conversations.count_documents({"briefing": {"$exists": True}}) == convs
        assert await db.ai_budget_alerts.count_documents({"rule": {"$exists": True}}) == alerts
        monkeypatch.undo()
        await db.ai_conversations.delete_many({"briefing": {"$exists": True}})  # tanpa ini, dedup harian melewati
        await _setting("briefing_roles", ["owner"])  # kontrol positif: menyala + anggaran ok -> jalan
        assert await briefing.daily_tick() == 1 and len(fake.calls) == 1
    finally:
        for k in ("briefing_enabled", "weekly_report_enabled", "budget_guard_enabled"):
            await _setting(k, False)
        await _setting("briefing_roles", ["owner", "sales_manager", "finance_manager", "project_manager"])
