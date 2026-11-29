"""Pesan suara WA: tanpa transkripsi, tanpa panggilan Claude; label + satu draf per 30 menit."""
import pytest

from ai import accuracy, consent, drafts, wa_agent
from ai.client import set_override
from ai.fake import FakeClaude
from core_utils import due_in, new_id, now_iso
from db import db, ORG_ID

ORG = ORG_ID
TEXT = ("Mohon maaf, asisten kami belum bisa mendengarkan pesan suara. Boleh tuliskan pertanyaannya di sini? "
        "Tim kami juga akan membantu Anda.")


@pytest.fixture(autouse=True)
async def _clean():
    await db.ai_drafts.delete_many({"org_id": ORG})
    yield
    set_override(None)


async def _conv():
    phone = f"+62813{int(new_id().replace('-', '')[:7], 16) % 90000000 + 10000000}"
    conv = {"id": new_id(), "org_id": ORG, "channel": "whatsapp", "contact_phone": phone, "contact_name": "Siti", "lead_id": None,
            "owner": None, "status": "new", "mode": "simulation", "unread": 1, "window_expires_at": due_in(hours=24), "created_at": now_iso(), "updated_at": now_iso()}
    await db.conversations.insert_one(dict(conv))
    await consent.mark_noticed(ORG, phone)
    return conv


async def _audio(conv):
    m = {"id": new_id(), "org_id": ORG, "conversation_id": conv["id"], "direction": "in", "body": "[audio]", "sender": "contact",
         "channel": "cloud", "mtype": "audio", "media": {"type": "audio", "media_id": "x"}, "created_at": now_iso()}
    await db.messages.insert_one(dict(m))
    return {"id": new_id(), "org_id": ORG, "conversation_id": conv["id"], "message_id": m["id"], "phone": conv["contact_phone"]}


async def test_voice_note_label_and_draft_without_claude():
    conv = await _conv()
    fake = FakeClaude([])
    set_override(fake)
    res = await wa_agent.process_job(await _audio(conv))
    assert res["status"] == "voice_note" and fake.calls == []
    lab = (await db.conversations.find_one({"id": conv["id"]}))["ai_label"]
    assert lab["status"] == "needs_sales" and lab["detail"] == "pesan suara"
    ds = await db.ai_drafts.find({"conversation_id": conv["id"]}).to_list(10)
    assert len(ds) == 1 and ds[0]["text"] == TEXT and ds[0]["status"] == "ready"
    assert await db.messages.count_documents({"conversation_id": conv["id"], "direction": "out"}) == 0


async def test_three_voice_notes_one_draft():
    conv = await _conv()
    set_override(FakeClaude([]))
    for _ in range(3):
        await wa_agent.process_job(await _audio(conv))
    assert await db.ai_drafts.count_documents({"conversation_id": conv["id"]}) == 1


async def test_stopped_contact_no_draft():
    conv = await _conv()
    await consent.handle_keyword(ORG, conv["contact_phone"], "STOP")
    set_override(FakeClaude([]))
    res = await wa_agent.process_job(await _audio(conv))
    assert res["status"] == "stopped"
    assert await db.ai_drafts.count_documents({"conversation_id": conv["id"]}) == 0


async def test_voice_draft_not_counted_in_accuracy():
    conv = await _conv()
    set_override(FakeClaude([]))
    res = await wa_agent.process_job(await _audio(conv))
    before = (await accuracy.stats(ORG, "sapaan_umum"))["samples"]
    out = await drafts.send(res["draft_id"], ORG, {"email": "sales@test"})
    assert out["status"] == "sent" and out["correct"] is True
    assert (await accuracy.stats(ORG, "sapaan_umum"))["samples"] == before
    assert await accuracy.maybe_sample({"id": res["draft_id"], "simulated": True}, rate=1.0) is False
