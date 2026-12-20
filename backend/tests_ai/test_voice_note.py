"""Pesan suara WA: tanpa transkripsi, tanpa panggilan Claude; label + satu draf per 30 menit."""
import json

import httpx
import pytest
import pytest_asyncio

import settings_store as ss
import storage
from ai import accuracy, consent, drafts, stt, wa_agent
from ai.client import set_override
from ai.fake import FakeClaude
from core_utils import due_in, new_id, now_iso
from db import db, ORG_ID
from tests_ai.helpers import ogg_bytes, voice_clean, voice_live, voice_mock

ORG = ORG_ID
TEXT = ("Mohon maaf, asisten kami belum bisa mendengarkan pesan suara. Boleh tuliskan pertanyaannya di sini? "
        "Tim kami juga akan membantu Anda.")


MODES = ("stok_harga", "simulasi_kpr", "lokasi_fasilitas", "jadwal_survei", "berkas_kpr",
         "tagihan_pembayaran", "progres_serah_terima", "komplain", "sapaan_umum")
PREFIX = "[Transkrip otomatis pesan suara, bisa keliru] "


@pytest_asyncio.fixture(autouse=True)
async def _clean(app):
    prior = await db.channel_accounts.find_one({"org_id": ORG, "code": "anthropic"})
    prior_modes = await ss.get("ai.category_modes", org_id=ORG)
    await voice_clean(prior)
    await db.ai_drafts.delete_many({"org_id": ORG})
    yield
    set_override(None)
    stt.TRANSPORT = None
    await voice_clean(prior)
    await ss.set_value("ai.category_modes", prior_modes, actor="uji", reason="reset", org_id=ORG)
    await db.ai_drafts.delete_many({"org_id": ORG})


def _tri(cat):
    return {"content": [{"type": "text", "text": json.dumps({"category": cat, "intent": "tanya", "objections": [],
                                                              "sentiment": "netral", "confidence": 0.9})}]}


def _txt(t):
    return {"content": [{"type": "text", "text": t}]}


async def _audio_stored(conv, seconds=8):
    rec = await storage.save_file(data=ogg_bytes(seconds), filename="ptt.ogg", content_type="audio/ogg", org_id=ORG,
                                  owner_type="conversation", owner_id=conv["id"], uploaded_by="uji")
    m = {"id": new_id(), "org_id": ORG, "conversation_id": conv["id"], "direction": "in", "body": "[audio]", "sender": "contact",
         "channel": "cloud", "mtype": "audio", "media": {"type": "audio", "file_id": rec["id"], "mime_type": "audio/ogg; codecs=opus"},
         "created_at": now_iso()}
    await db.messages.insert_one(dict(m))
    return {"id": new_id(), "org_id": ORG, "conversation_id": conv["id"], "message_id": m["id"], "phone": conv["contact_phone"]}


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


async def _auto_stok():
    await ss.set_value("ai.category_modes", {c: ("auto" if c == "stok_harga" else "draft") for c in MODES},
                       actor="uji", reason="uji", org_id=ORG)


async def test_voice_note_transcribed_to_draft():
    await voice_live()
    await _auto_stok()
    seen = voice_mock(lambda r: httpx.Response(200, json={"text": "unit tipe 45 masih ada?"}))
    conv = await _conv()
    job = await _audio_stored(conv)
    fake = FakeClaude([_tri("stok_harga"), _txt("Tipe 45 masih tersedia.")])
    set_override(fake)
    res = await wa_agent.process_job(job)
    assert res["status"] == "draft" and len(seen) == 1
    d = await db.ai_drafts.find_one({"conversation_id": conv["id"]})
    assert d["status"] == "ready" and d["mode"] == "draft" and "dari_pesan_suara" in d["flags"]  # kategori auto -> draf
    assert await db.messages.count_documents({"conversation_id": conv["id"], "direction": "out"}) == 0
    m = await db.messages.find_one({"id": job["message_id"]})
    assert m["media"]["transcript"] == "unit tipe 45 masih ada?" and m["body"] == "[audio]"
    last = fake.calls[-1]["messages"][-1]["content"]
    assert (last if isinstance(last, str) else json.dumps(last)).startswith(PREFIX) or PREFIX + "unit tipe 45" in json.dumps(last, ensure_ascii=False)


async def test_voice_note_retry_reuses_transcript():
    await voice_live()
    seen = voice_mock(lambda r: httpx.Response(200, json={"text": "ada unit?"}))
    conv = await _conv()
    job = await _audio_stored(conv)
    set_override(FakeClaude([_tri("stok_harga"), _txt("Ada."), _tri("stok_harga"), _txt("Ada.")]))
    await wa_agent.process_job(job)
    await wa_agent.process_job(job)
    assert len(seen) == 1


async def test_voice_note_contact_daily_limit():
    await voice_live()
    await ss.set_value("ai.voice_wa_daily_limit", 1, actor="uji", reason="uji", org_id=ORG)
    voice_mock(lambda r: httpx.Response(200, json={"text": "halo"}))
    conv = await _conv()
    first = await _audio_stored(conv)
    set_override(FakeClaude([_tri("sapaan_umum"), _txt("Halo.")]))
    await wa_agent.process_job(first)
    second = await _audio_stored(conv)
    res = await wa_agent.process_job(second)
    assert res["status"] == "voice_note"
    m = await db.messages.find_one({"id": second["message_id"]})
    assert m["media"]["transcript_error"] == "limit"


async def test_voice_note_too_long_falls_back():
    await voice_live()
    seen = voice_mock(lambda r: httpx.Response(200, json={"text": "x"}))
    conv = await _conv()
    job = await _audio_stored(conv, seconds=400)
    res = await wa_agent.process_job(job)
    assert res["status"] == "voice_note" and seen == []
    assert (await db.messages.find_one({"id": job["message_id"]}))["media"]["transcript_error"] == "too_long"
    assert (await db.ai_drafts.find_one({"conversation_id": conv["id"]}))["text"] == TEXT


async def test_voice_note_provider_error_falls_back():
    await voice_live()
    voice_mock(lambda r: httpx.Response(500, text="x"))
    conv = await _conv()
    job = await _audio_stored(conv)
    res = await wa_agent.process_job(job)
    assert res["status"] == "voice_note"
    assert (await db.messages.find_one({"id": job["message_id"]}))["media"]["transcript_error"] == "provider_error"


def _count_reads(monkeypatch, fail=False):
    reads = []
    orig = storage.get_file_bytes

    async def get_file_bytes(*a, **k):
        reads.append(a)
        if fail:
            raise OSError("berkas hilang")
        return await orig(*a, **k)
    monkeypatch.setattr(storage, "get_file_bytes", get_file_bytes)
    return reads


async def test_voice_note_not_live_untouched(monkeypatch):
    conv = await _conv()
    job = await _audio_stored(conv)
    reads = _count_reads(monkeypatch)
    set_override(FakeClaude([]))
    res = await wa_agent.process_job(job)
    assert res["status"] == "voice_note" and reads == []   # suara tidak live: berkas tidak dibaca
    assert "transcript_error" not in (await db.messages.find_one({"id": job["message_id"]}))["media"]


async def test_voice_note_unreadable_file_falls_back(monkeypatch):
    await voice_live()
    seen = voice_mock(lambda r: httpx.Response(200, json={"text": "x"}))
    conv = await _conv()
    job = await _audio_stored(conv)
    reads = _count_reads(monkeypatch, fail=True)
    set_override(FakeClaude([]))
    res = await wa_agent.process_job(job)
    assert res["status"] == "voice_note" and len(reads) == 1 and seen == []
    assert (await db.messages.find_one({"id": job["message_id"]}))["media"]["transcript_error"] == "file_unreadable"
    assert (await db.ai_drafts.find_one({"conversation_id": conv["id"]}))["text"] == TEXT


async def test_spoken_digits_not_verification(monkeypatch):
    await voice_live()
    voice_mock(lambda r: httpx.Response(200, json={"text": "1234"}))
    conv = await _conv()
    pending = {"category": "tagihan_pembayaran", "text": "berapa tagihan saya"}
    await db.conversations.update_one({"id": conv["id"]}, {"$set": {"ai_pending_verify": pending}})
    job = await _audio_stored(conv)
    calls = []

    async def check(*a, **k):
        calls.append(a)
        return True
    monkeypatch.setattr(wa_agent.identity, "check", check)
    fake = FakeClaude([])
    set_override(fake)
    await wa_agent.process_job(job)
    assert calls == [] and fake.calls == []
    assert (await db.conversations.find_one({"id": conv["id"]}))["ai_pending_verify"] == pending
    d = await db.ai_drafts.find_one({"conversation_id": conv["id"]})
    assert d["text"] == wa_agent.VOICE_VERIFY_DRAFT and d["mode"] == "draft" and "dari_pesan_suara" in d["flags"]
    assert (await db.messages.find_one({"id": job["message_id"]}))["media"]["transcript"] == "1234"


async def test_voice_origin_survives_verification(monkeypatch):
    await voice_live()
    await ss.set_value("ai.category_modes", {c: ("auto" if c == "tagihan_pembayaran" else "draft") for c in MODES},
                       actor="uji", reason="uji", org_id=ORG)
    voice_mock(lambda r: httpx.Response(200, json={"text": "berapa tagihan saya"}))
    conv = await _conv()
    set_override(FakeClaude([_tri("tagihan_pembayaran")]))
    await wa_agent.process_job(await _audio_stored(conv))
    assert (await db.conversations.find_one({"id": conv["id"]}))["ai_pending_verify"]["from_voice"] is True

    async def check(*a, **k):
        return True
    async def verified(*a, **k):
        return True
    monkeypatch.setattr(wa_agent.identity, "check", check)
    monkeypatch.setattr(wa_agent.identity, "is_verified", verified)
    typed = {"id": new_id(), "org_id": ORG, "conversation_id": conv["id"], "direction": "in", "body": "1234", "sender": "contact",
             "channel": "cloud", "created_at": now_iso()}
    await db.messages.insert_one(dict(typed))
    fake = FakeClaude([_txt("Tagihan Anda Rp 1.000.000.")])
    set_override(fake)
    await wa_agent.process_job({"id": new_id(), "org_id": ORG, "conversation_id": conv["id"], "message_id": typed["id"], "phone": conv["contact_phone"]})
    d = (await db.ai_drafts.find({"conversation_id": conv["id"]}).sort("at", -1).to_list(5))[0]
    assert d["text"].startswith("Tagihan Anda")
    assert d["mode"] == "draft" and d["status"] == "ready" and "dari_pesan_suara" in d["flags"]
    assert PREFIX in json.dumps(fake.calls[0]["messages"], ensure_ascii=False)
    assert await db.messages.count_documents({"conversation_id": conv["id"], "direction": "out"}) == 0


@pytest.mark.parametrize("text, expected", [
    ("1234", True), ("1 2 3 4", True), ("12-34", True), ("nomornya 12.34 ya", True),
    ("1, 2, 3, 4", True), ("1,2,3,4", True), ("rumah 2, lantai 3", False),
    ("satu dua tiga empat", True), ("Nol, delapan, kosong, sembilan.", True), ("SATU-DUA-TIGA-EMPAT", True),
    ("unit tipe 45 masih ada?", False), ("harga 500 juta", False), ("1 2 3", False), ("satu dua tiga", False),
    ("satu dua tiga unit empat", False), ("", False),
])
def test_looks_like_verify_answer(text, expected):
    assert wa_agent.looks_like_verify_answer(text) is expected


async def _pending_conv(transcript):
    await voice_live()
    voice_mock(lambda r: httpx.Response(200, json={"text": transcript}))
    conv = await _conv()
    pending = {"category": "tagihan_pembayaran", "text": "berapa tagihan saya"}   # verifikasi lama, diketik (tanpa from_voice)
    await db.conversations.update_one({"id": conv["id"]}, {"$set": {"ai_pending_verify": pending}})
    return conv, pending


@pytest.mark.parametrize("transcript", ["unit tipe 45 masih ada?", "rumah 2, lantai 3"])
async def test_stale_pending_unrelated_voice_note_processed_normally(transcript):
    conv, pending = await _pending_conv(transcript)
    fake = FakeClaude([_tri("stok_harga"), _txt("Tipe 45 masih tersedia.")])
    set_override(fake)
    res = await wa_agent.process_job(await _audio_stored(conv))
    assert res["status"] == "draft" and res["category"] == "stok_harga"
    assert transcript in json.dumps(fake.calls[0]["messages"], ensure_ascii=False)   # pemilah dipanggil
    assert PREFIX in json.dumps(fake.calls[-1]["messages"], ensure_ascii=False)
    d = await db.ai_drafts.find_one({"conversation_id": conv["id"]})
    assert d["text"] == "Tipe 45 masih tersedia." and d["mode"] == "draft" and "dari_pesan_suara" in d["flags"]
    assert (await db.conversations.find_one({"id": conv["id"]}))["ai_pending_verify"] == pending


@pytest.mark.parametrize("transcript", ["satu dua tiga empat", "1 2 3 4", "1, 2, 3, 4"])
async def test_spoken_answer_during_pending_gets_template(transcript):
    conv, pending = await _pending_conv(transcript)
    fake = FakeClaude([])
    set_override(fake)
    await wa_agent.process_job(await _audio_stored(conv))
    assert fake.calls == []
    d = await db.ai_drafts.find_one({"conversation_id": conv["id"]})
    assert d["text"] == wa_agent.VOICE_VERIFY_DRAFT and d["mode"] == "draft"
    assert (await db.conversations.find_one({"id": conv["id"]}))["ai_pending_verify"] == pending


async def test_voice_verify_template_once_per_30_minutes():
    conv, pending = await _pending_conv("1234")
    fake = FakeClaude([])
    set_override(fake)
    first = await wa_agent.process_job(await _audio_stored(conv))
    second = await wa_agent.process_job(await _audio_stored(conv))
    assert first["status"] == "draft" and second["status"] == "voice_verify_pending" and fake.calls == []
    assert await db.ai_drafts.count_documents({"conversation_id": conv["id"]}) == 1
    assert (await db.conversations.find_one({"id": conv["id"]}))["ai_label"]["status"] == "needs_sales"
