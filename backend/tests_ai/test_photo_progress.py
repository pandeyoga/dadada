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


async def test_photo_card_shows_real_action(client, login, auth):
    """Kritis: perkiraan baru yang berbeda menggantikan kartu lama; daftar mengirim aksi NYATA (angka & status)."""
    await ss.set_value("ai.photo_progress_enabled", True, actor="t", reason="uji", org_id=ORG_ID)
    pid, ph = await _phase(20)
    first = await _run(pid, ph, 75, 85)    # usulan A: 80%
    second = await _run(pid, ph, 45, 55)   # usulan B: 50% -> A digantikan, tidak dipakai ulang
    assert first["action_id"] and second["action_id"] and first["action_id"] != second["action_id"]
    a = await db.ai_actions.find_one({"id": first["action_id"]}, {"_id": 0})
    assert a["status"] == "rejected" and a["superseded"] is True
    tok = await login("owner@sipro.co.id")
    r = await client.post(f"/api/ai/actions/{first['action_id']}/approve", headers=auth(tok))
    assert r.status_code == 409  # kartu lama tidak bisa lagi menjalankan 80%
    rows = (await client.get("/api/ai/photo-progress", headers=auth(tok), params={"phase_id": ph})).json()["data"]
    by = {x["id"]: x for x in rows}
    assert by[second["id"]]["action"] == {"id": second["action_id"], "status": "pending", "progress": 50,
                                          "recorded_at_proposal": 20}
    assert by[first["id"]]["action"]["status"] == "rejected" and by[first["id"]]["source"] == "construction_log"
    third = await _run(pid, ph, 45, 55)    # perkiraan sama -> kartu B dipakai lagi
    assert third["action_id"] == second["action_id"]
    assert (await db.construction_phases.find_one({"id": ph}))["progress"] == 20


async def test_stale_photo_card_never_regresses(client, login, auth):
    """Progres diubah manual -> kartu pending basi ditolak sistem; kartu yang progres tercatatnya sudah berubah -> 409."""
    pid, ph = await _phase(20)
    await db.projects.update_one({"id": pid}, {"$set": {"members": ["owner@sipro.co.id"]}})
    first = await _run(pid, ph, 75, 85)  # usulan 20 -> 80
    tok = await login("owner@sipro.co.id")
    r = await client.post(f"/api/construction/phases/{ph}/progress", headers=auth(tok), json={"progress": 85})
    assert r.status_code == 200, r.text
    a = await db.ai_actions.find_one({"id": first["action_id"]}, {"_id": 0})
    assert a["status"] == "rejected" and a["superseded"] and "diubah" in a["reject_reason"]
    assert (await client.post(f"/api/ai/actions/{a['id']}/approve", headers=auth(tok))).status_code == 409
    second = await _run(pid, ph, 45, 55)  # usulan 85 -> 50
    await db.construction_phases.update_one({"id": ph}, {"$set": {"progress": 90}})  # berubah lewat jalur lain
    r = await client.post(f"/api/ai/actions/{second['action_id']}/approve", headers=auth(tok))
    assert r.status_code == 409 and "basi" in r.json()["detail"]
    assert (await db.construction_phases.find_one({"id": ph}))["progress"] == 90
    assert (await db.ai_actions.find_one({"id": second["action_id"]}))["status"] == "rejected"


async def test_site_construction_approver_without_copilot(client, login, auth):
    """Izin sendiri: pengguna `construction.update` tanpa `ai_copilot.use` boleh menyetujui kartu foto konstruksi,
    tetapi 403 untuk aksi non-konstruksi (mis. lead)."""
    from ai import actions
    from tests_ai.helpers import ctx_for, make_lead
    pid, ph = await _phase(20)
    await db.projects.update_one({"id": pid}, {"$set": {"members": ["site@sipro.co.id"]}})
    ins = await _run(pid, ph, 75, 85)
    site = await login("site@sipro.co.id")
    r = await client.post(f"/api/ai/actions/{ins['action_id']}/approve", headers=auth(site))
    assert r.status_code == 200, r.text
    assert (await db.construction_phases.find_one({"id": ph}))["progress"] == 80
    owner = await login("owner@sipro.co.id")
    lead = await make_lead(client, auth, owner, "Lead Izin Foto")
    from tests_ai.test_actions import _propose
    res = await _propose(await ctx_for("owner@sipro.co.id", owner), "ubah_tahap_lead",
                         {"lead_id": lead["id"], "tahap_baru": "nurturing", "alasan": "x"})
    res["action_id"] = res["id"]
    r = await client.post(f"/api/ai/actions/{res['action_id']}/approve", headers=auth(site))
    assert r.status_code == 403
    assert (await actions.get(res["action_id"]))["status"] == "pending"


async def _file(name="f.png"):
    import storage
    return await storage.save_file(data=b"\x89PNG\r\n\x1a\n" + b"0" * 64, filename=name, content_type="image/png",
                                   org_id=ORG_ID, owner_type="photo_test", owner_id="x", uploaded_by="t", tag="t", optimize=False)


async def test_source_photos_are_suggestion_only():
    """Foto buku harian & bukti langkah: insight tanpa kartu usulan (action null), walau selisih besar."""
    pid = new_id()
    await db.projects.insert_one({"id": pid, "org_id": ORG_ID, "name": "Proyek Sumber", "code": f"PS-{pid[:4]}",
                                  "members": [], "construction_progress": 10})
    f1, f2 = await _file("d.png"), await _file("e.png")
    did, bid = new_id(), new_id()
    await db.site_diaries.insert_one({"id": did, "org_id": ORG_ID, "project_id": pid, "log_date": now_iso(),
                                      "photos": [f1["id"]], "created_at": now_iso()})
    await db.build_items.insert_one({"id": bid, "org_id": ORG_ID, "project_id": pid, "name": "Plester", "status": "in_progress",
                                     "evidence": [{"file_id": f2["id"], "content_type": "image/png", "attached_at": now_iso()}]})
    for kw in ({"diary_id": did}, {"build_item_id": bid}):
        set_override(FakeClaude([_reply(80, 90)]))
        t = await pp.source_target(ORG_ID, **kw)
        ins = await pp.analyze_source(ORG_ID, t, actor="t@x")
        assert ins["action_id"] is None
        row = (await pp.with_actions([dict(ins)]))[0]
        assert row["action"] is None
    assert await db.ai_actions.count_documents({"entity_id": {"$in": [did, bid, pid]}}) == 0


async def test_daily_limit_counts_failures():
    """Gagal (JSON rusak, galat sementara) tetap memakai jatah harian: tak ada panggilan Claude di atas batas."""
    from datetime import datetime, timedelta, timezone
    pid, ph = await _phase(10)
    await ss.set_value("ai.photo_progress_enabled", True, actor="t", reason="uji", org_id=ORG_ID)
    day = (datetime.now(timezone.utc) + timedelta(hours=7)).strftime("%Y-%m-%d")
    start = (datetime.strptime(day, "%Y-%m-%d").replace(tzinfo=timezone.utc) - timedelta(hours=7)).isoformat()
    base = await db.ai_photo_insights.count_documents({"org_id": ORG_ID, "trigger": "auto", "created_at": {"$gte": start}})
    await ss.set_value("ai.photo_progress_daily_limit", base + 2, actor="t", reason="uji", org_id=ORG_ID)
    for _ in range(4):
        await db.construction_logs.insert_one({
            "id": new_id(), "org_id": ORG_ID, "project_id": pid, "phase_id": ph, "unit_id": None, "type": "progress",
            "progress": 10, "note": "foto", "photo": PNG, "actor": "t@x", "created_at": now_iso()})
    fake = FakeClaude([{"content": [{"type": "text", "text": "bukan json"}]}, RuntimeError("layanan gangguan")]
                      + [_reply(12, 18)] * 6)
    set_override(fake)
    assert await pp.daily_tick() == 0
    assert len(fake.calls) == 2
    assert await pp.daily_tick() == 0  # jatah habis oleh dua percobaan gagal
    assert len(fake.calls) == 2
