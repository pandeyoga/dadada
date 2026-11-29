"""2e — analisis progres dari foto: aturan usulan & batas harian."""
import base64
import json

import pytest

import settings_store as ss
from ai import photo_progress as pp
from ai.client import set_override
from ai.fake import FakeClaude
from core_utils import new_id, now_iso
from db import db, ORG_ID

PNG = base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"\x00" * 32).decode()


@pytest.fixture(autouse=True)
def _reset():
    yield
    set_override(None)


def _reply(lo, hi):
    return {"content": [{"type": "text", "text": json.dumps({
        "stage_seen": "Pasangan dinding", "progress_low": lo, "progress_high": hi, "items_seen": ["bata"],
        "issues": [{"type": "k3", "text": "Pekerja tanpa helm"}], "suggestion": "Lanjutkan plester."})}]}


async def _phase(progress, work_category=None):
    pid, ph = new_id(), new_id()
    await db.projects.insert_one({"id": pid, "org_id": ORG_ID, "name": "Proyek Foto", "code": f"PF-{pid[:4]}", "members": []})
    await db.construction_phases.insert_one({
        "id": ph, "org_id": ORG_ID, "project_id": pid, "name": "Dinding", "weight": 10, "progress": progress,
        "status": "in_progress", "work_category": work_category, "order": 1, "created_at": now_iso()})
    return pid, ph


async def _run(pid, ph, lo, hi, log_id=None):
    set_override(FakeClaude([_reply(lo, hi)]))
    return await pp.analyze(org_id=ORG_ID, project_id=pid, phase_id=ph, photo_b64=PNG, log_id=log_id, actor="t@x")


async def test_photo_proposal_rules():
    pid, ph = await _phase(20)
    ins = await _run(pid, ph, 45, 55)
    assert ins["progress_range"] == [45, 55] and ins["action_id"]
    act = await db.ai_actions.find_one({"id": ins["action_id"]})
    assert act["status"] == "pending" and act["payload"]["json"]["progress"] == 50 and act["permission"] == "update"
    assert act["payload"]["path"] == f"/api/construction/phases/{ph}/progress"
    assert (await db.construction_phases.find_one({"id": ph}))["progress"] == 20  # AI tidak menulis fase
    # fase otomatis: saran saja
    pid2, ph2 = await _phase(20, "dinding")
    ins2 = await _run(pid2, ph2, 45, 55)
    assert ins2["action_id"] is None and "verifikasi item jadwal unit" in ins2["suggestion"]
    assert await db.ai_actions.count_documents({"entity_id": ph2}) == 0
    # selisih < 15
    pid3, ph3 = await _phase(20)
    ins3 = await _run(pid3, ph3, 25, 35)
    assert ins3["action_id"] is None and await db.ai_actions.count_documents({"entity_id": ph3}) == 0


async def test_photo_daily_limit():
    pid, ph = await _phase(10)
    await ss.set_value("ai.photo_progress_enabled", True, actor="t", reason="uji", org_id=ORG_ID)
    await ss.set_value("ai.photo_progress_daily_limit", 2, actor="t", reason="uji", org_id=ORG_ID)
    ids = []
    for _ in range(3):
        lid = new_id()
        ids.append(lid)
        await db.construction_logs.insert_one({
            "id": lid, "org_id": ORG_ID, "project_id": pid, "phase_id": ph, "unit_id": None, "type": "progress",
            "progress": 10, "note": "foto", "photo": PNG, "actor": "t@x", "created_at": now_iso()})
    set_override(FakeClaude([_reply(12, 18) for _ in range(5)]))
    assert await pp.daily_tick() == 2
    assert await db.ai_photo_insights.count_documents({"log_id": {"$in": ids}}) == 2
    assert await pp.daily_tick() == 0  # batas harian tercapai
