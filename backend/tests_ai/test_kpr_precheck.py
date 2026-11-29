"""Cek berkas pra-KPR (Estora AI tahap 2d): masking, kekurangan, dan izin dokumen WA."""
import json

import pytest

import storage
import settings_store as ss
from ai import consent, kpr_precheck, wa_agent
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
        m = {"id": new_id(), "org_id": ORG, "conversation_id": conv["id"], "direction": "in", "body": "[gambar]", "mtype": "image",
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
