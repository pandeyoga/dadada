"""Cek berkas pra-KPR (Estora AI tahap 2d): masking, kekurangan, dan izin dokumen WA."""
import json

import pytest

import storage
import settings_store as ss
from ai import budget, consent, kpr_precheck, wa_agent
from ai.client import set_override
from ai.fake import FakeClaude
from core_utils import due_in, new_id, now_iso
from db import db, ORG_ID
from tests_ai.helpers import make_lead

ORG = ORG_ID
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 64


@pytest.fixture(autouse=True)
async def _on():
    await ss.set_value("ai.kpr_precheck_enabled", True, actor="test", reason="t", org_id=ORG)
    yield
    set_override(None)
    await ss.set_value("ai.kpr_precheck_enabled", False, actor="test", reason="t", org_id=ORG)


def _doc(n, jenis, nama="Budi Santoso", **kw):
    return {"berkas": n, "jenis": jenis, "terbaca": True, "nama": nama, "nik": "", "nomor_rekening": "",
            "periode": "", "berlaku_sampai": "", "masalah": [], **kw}


def _resp(*docs):
    return {"content": [{"type": "text", "text": json.dumps({"documents": list(docs)})}]}


async def _file(name="ktp.png"):
    return await storage.save_file(data=PNG, filename=name, content_type="image/png", org_id=ORG, owner_type="kpr_precheck",
                                   owner_id="x", uploaded_by="test", tag="kpr_precheck", optimize=False)


async def test_precheck_masks_nik_and_label(client, login, auth):
    tok = await login("owner@sipro.co.id")
    lead = await make_lead(client, auth, tok)
    fake = FakeClaude([_resp(_doc(1, "ktp", nik="3201234567891234", nomor_rekening="1234567890123"))])
    set_override(fake)
    r = await client.post("/api/ai/kpr-precheck", headers=auth(tok), data={"lead_id": lead["id"], "profile": "karyawan"},
                          files=[("files", ("ktp.png", PNG, "image/png"))])
    assert r.status_code == 200, r.text
    d = r.json()["data"]
    assert d["note"] == "Pemeriksaan awal, bukan keputusan bank"
    assert d["documents"][0]["nik"] == "************1234" and d["documents"][0]["nomor_rekening"] == "*********0123"
    stored = await db.ai_kpr_prechecks.find_one({"id": d["id"]})
    assert "3201234567891234" not in json.dumps(stored, default=str)
    assert fake.calls[0]["effort"] == "medium" and fake.calls[0]["output_format"]["type"] == "json_schema"
    assert await db.files.count_documents({"owner_type": "kpr_precheck", "owner_id": lead["id"]}) == 1
    g = await client.get(f"/api/ai/kpr-precheck?lead_id={lead['id']}", headers=auth(tok))
    assert g.status_code == 200 and g.json()["data"][0]["id"] == d["id"]


async def test_precheck_missing_docs():
    set_override(FakeClaude([_resp(_doc(1, "ktp"), _doc(2, "kk"))]))
    files = [{"file_id": (await _file())["id"], "content_type": "image/png"} for _ in range(2)]
    p = await kpr_precheck.run(org_id=ORG, files=files, profile="karyawan", source="staff", actor="t")
    assert p["status"] == "kurang"
    assert p["missing"] == ["NPWP", "Slip gaji", "Rekening koran", "SK kerja"]


async def test_wa_document_requires_optin():
    phone = f"+62813{70000000 + int(new_id().replace('-', '')[:6], 16) % 9999999}"
    conv = {"id": new_id(), "org_id": ORG, "channel": "whatsapp", "contact_phone": phone, "contact_name": "Budi", "lead_id": None,
            "owner": None, "status": "new", "mode": "simulation", "unread": 1, "window_expires_at": due_in(hours=24),
            "created_at": now_iso(), "updated_at": now_iso()}
    await db.conversations.insert_one(dict(conv))
    await consent.mark_noticed(ORG, phone)

    async def image_job():
        f = await _file()
        m = {"id": new_id(), "org_id": ORG, "conversation_id": conv["id"], "direction": "in", "body": "ini berkas KPR saya (KTP)", "mtype": "image",
             "media": {"type": "image", "mime_type": "image/png", "file_id": f["id"]}, "sender": "contact", "channel": "cloud",
             "created_at": now_iso()}
        await db.messages.insert_one(dict(m))
        return {"id": new_id(), "org_id": ORG, "conversation_id": conv["id"], "message_id": m["id"], "phone": phone}

    fake = FakeClaude([_resp(_doc(1, "ktp"))])
    set_override(fake)
    res = await wa_agent.process_job(await image_job())
    assert res["pending_optin"] == "documents" and fake.calls == []
    assert await db.ai_kpr_prechecks.count_documents({"conversation_id": conv["id"]}) == 0
    draft = await db.ai_drafts.find_one({"conversation_id": conv["id"], "status": "ready"})
    assert "Balas YA" in draft["text"]
    assert (await consent.state(ORG, phone))["pending_optin"] == "documents"
    assert await consent.handle_keyword(ORG, phone, "YA") == "yes"
    res = await wa_agent.process_job(await image_job())
    assert res["status"] == "draft" and "precheck_id" in res and len(fake.calls) == 1
    assert await db.ai_kpr_prechecks.count_documents({"conversation_id": conv["id"], "source": "wa"}) == 1


async def test_precheck_stops_on_ai_budget(client, login, auth, monkeypatch):
    """Penting #1: anggaran AI `stop` -> endpoint staf menolak SEBELUM berkas disimpan atau Claude dipanggil."""
    tok = await login("owner@sipro.co.id")
    lead = await make_lead(client, auth, tok, "Lead Anggaran")
    fake = FakeClaude([_resp(_doc(1, "ktp"))])
    set_override(fake)

    async def stop(org_id=ORG):
        return {"state": "stop", "spent_idr": 1, "limit_idr": 1, "pct": 100.0}
    monkeypatch.setattr(budget, "budget_state", stop)
    r = await client.post("/api/ai/kpr-precheck", headers=auth(tok), data={"lead_id": lead["id"], "profile": "karyawan"},
                          files=[("files", ("ktp.png", PNG, "image/png"))])
    assert r.status_code == 409 and "Anggaran" in r.json()["detail"]
    assert fake.calls == [] and await db.files.count_documents({"owner_type": "kpr_precheck", "owner_id": lead["id"]}) == 0
    with pytest.raises(kpr_precheck.PrecheckError) as ei:  # jalur WA ikut terlindungi di dalam `run`
        await kpr_precheck.run(org_id=ORG, files=[{"file_id": (await _file())["id"], "content_type": "image/png"}],
                               profile="karyawan", source="wa", actor="ai-wa")
    assert ei.value.status == 409 and fake.calls == []


async def test_precheck_requires_customer_view(client, login, auth):
    """Penting #2 + putusan 4: tanpa customers.view (walau punya Copilot) -> 403, berkas asli tak bisa diunduh."""
    cust = await db.customers.find_one({"org_id": ORG}, {"_id": 0, "id": 1})
    if not cust:
        cust = {"id": new_id()}
        await db.customers.insert_one({"id": cust["id"], "org_id": ORG, "name": "Pelanggan KPR", "created_at": now_iso()})
    f = await storage.save_file(data=PNG, filename="ktp.png", content_type="image/png", org_id=ORG, owner_type="kpr_precheck",
                                owner_id=cust["id"], uploaded_by="test", tag="kpr_precheck", optimize=False)
    tok = await login("manager@sipro.co.id")  # sales_manager: punya ai_copilot.use & customers.view
    assert (await client.get(f"/api/ai/kpr-precheck?customer_id={cust['id']}", headers=auth(tok))).status_code == 200
    assert (await client.get(f"/api/files/{f['id']}", headers=auth(tok))).status_code == 200
    prev = await db.permission_settings.find_one({"key": "rbac_matrix"})
    matrix = dict((prev or {}).get("matrix") or {})
    revoked = {**matrix, "customers": {**matrix.get("customers", {}), "sales_manager": []}}
    await db.permission_settings.update_one({"key": "rbac_matrix"}, {"$set": {"matrix": revoked}}, upsert=True)
    try:
        g = await client.get(f"/api/ai/kpr-precheck?customer_id={cust['id']}", headers=auth(tok))
        p = await client.post("/api/ai/kpr-precheck", headers=auth(tok), data={"customer_id": cust["id"], "profile": "karyawan"},
                              files=[("files", ("ktp.png", PNG, "image/png"))])
        dl = await client.get(f"/api/files/{f['id']}", headers=auth(tok))
        listed = await client.get("/api/files", headers=auth(tok), params={"owner_type": "kpr_precheck", "owner_id": cust["id"]})
    finally:
        if prev:
            await db.permission_settings.update_one({"key": "rbac_matrix"}, {"$set": {"matrix": matrix}})
        else:
            await db.permission_settings.delete_one({"key": "rbac_matrix"})
    assert g.status_code == 403 and p.status_code == 403 and dl.status_code == 404 and listed.status_code == 404


async def test_expired_document_not_lengkap():
    """Penting #5: KTP kedaluwarsa / slip gaji lama -> bukan `lengkap`; draf WA menyebut masalahnya."""
    full = ("ktp", "kk", "npwp", "slip_gaji", "rekening_koran", "sk_kerja")
    files = [{"file_id": (await _file())["id"], "content_type": "image/png"} for _ in full]
    docs = [_doc(i + 1, j, berlaku_sampai="2020-01-31" if j == "ktp" else "",
                 nama="Ibu Kepala Keluarga" if j == "kk" else "Budi Santoso") for i, j in enumerate(full)]
    set_override(FakeClaude([_resp(*docs), _resp(*[_doc(i + 1, j) for i, j in enumerate(full)])]))
    p = await kpr_precheck.run(org_id=ORG, files=files, profile="karyawan", source="staff", actor="t")
    assert p["status"] == "kurang" and p["missing"] == [] and p["needs_fix"] == ["KTP"]
    assert p["name_mismatch"] is False  # nama di KK (kepala keluarga) wajar berbeda
    ktp = next(d for d in p["documents"] if d["jenis"] == "ktp")
    assert ktp["berlaku"] is False and ktp["kedaluwarsa"] and "Masa berlaku sudah lewat" in ktp["masalah"]
    assert next(d for d in p["documents"] if d["jenis"] == "npwp")["berlaku"] is None  # tanpa info masa berlaku
    assert "KTP: Masa berlaku sudah lewat" in kpr_precheck.reply_text(p)
    ok = await kpr_precheck.run(org_id=ORG, files=files, profile="karyawan", source="staff", actor="t")
    assert ok["status"] == "lengkap"
    assert kpr_precheck.reply_text(ok, simulated=True).startswith("[Draf simulasi")


async def test_wa_kpr_debounce_two_images_one_precheck():
    """Dua foto berkas beruntun: job foto pertama diringkas (skipped), hanya job foto terakhir memeriksa -> satu pemeriksaan."""
    phone = f"+62813{80000000 + int(new_id().replace('-', '')[:6], 16) % 9999999}"
    conv = {"id": new_id(), "org_id": ORG, "channel": "whatsapp", "contact_phone": phone, "contact_name": "Budi", "lead_id": None,
            "owner": None, "status": "new", "mode": "simulation", "unread": 1, "window_expires_at": due_in(hours=24),
            "created_at": now_iso(), "updated_at": now_iso()}
    await db.conversations.insert_one(dict(conv))
    await consent.mark_noticed(ORG, phone)
    await consent.ask_optin(ORG, phone, "documents")
    assert await consent.handle_keyword(ORG, phone, "YA") == "yes"
    jobs = []
    for name in ("ktp.png", "slip gaji.png"):
        f = await _file(name)
        m = {"id": new_id(), "org_id": ORG, "conversation_id": conv["id"], "direction": "in", "body": "berkas KPR", "mtype": "image",
             "media": {"type": "image", "mime_type": "image/png", "file_id": f["id"]}, "sender": "contact", "channel": "cloud",
             "created_at": now_iso()}
        await db.messages.insert_one(dict(m))
        jobs.append({"id": new_id(), "org_id": ORG, "conversation_id": conv["id"], "message_id": m["id"], "phone": phone})
    fake = FakeClaude([_resp(_doc(1, "ktp"), _doc(2, "slip_gaji"))])
    set_override(fake)
    first = await wa_agent.process_job(jobs[0])
    assert first["status"] == "skipped" and fake.calls == []
    second = await wa_agent.process_job(jobs[1])
    assert second["status"] == "draft" and len(fake.calls) == 1
    assert await db.ai_kpr_prechecks.count_documents({"conversation_id": conv["id"]}) == 1
