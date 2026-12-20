"""Agen penjualan WhatsApp: antrean `ai_jobs` -> pemilah -> draf (atau balasan otomatis bertahap) -> ringkasan lead.

Aturan keselamatan (urutan penting):
STOP/manusia dihormati -> anggaran `stop` menghentikan semuanya -> kategori terkunci = serahkan ke sales (tanpa draf) ->
data pribadi hanya setelah verifikasi -> kirim otomatis HANYA bila mode `auto`, kanal resmi, jendela 24 jam terbuka,
gerbang akurasi masih lolos, dan tidak ada usulan aksi/penanda risiko.
Isi pesan pelanggan selalu data tak tepercaya (dibungkus `prompts`/agen); alat WA tidak punya akses data kontak lain.
"""
import asyncio
import logging
import re
from datetime import datetime, timedelta, timezone

import settings_store as ss
import wa_gateway as gw
from ai import accuracy, budget, config, consent, conversations, drafts, identity, insights, kpr_precheck, summarize, triage, voice_wa
from ai.agent import run_turn
from ai.tools import internal_api
from ai.tools.registry import ToolContext
from core_utils import new_id, now_iso
from db import db

logger = logging.getLogger("estora.ai.wa_agent")
PERSONAL = ("tagihan_pembayaran", "progres_serah_terima")  # butuh verifikasi identitas
# Pertanyaan berkas KPR yang menanyakan status pengajuan MILIK pembeli juga butuh verifikasi (pertanyaan syarat umum tidak).
KPR_STATUS = re.compile(r"\b(status|sampai mana|sudah (disetujui|di-?acc|acc|cair)|sp3k|akad|pengajuan saya|kpr saya)\b", re.I)
VERIFY_ANSWER = re.compile(r"\s*\d{4}\s*")
STALE_MIN = 10
MAX_ATTEMPTS = 3
RISKY = re.compile(r"\b(diskon|potongan harga|cashback|gratis|bebas biaya|refund|pengembalian dana|dijamin|pasti disetujui|harga khusus)\b", re.I)
LONG_DIGITS = re.compile(r"\d{12,}")
DEFAULT_ANSWER_FAIL = ("Verifikasi belum berhasil. Mohon kirim 4 digit terakhir NIK pembeli yang terdaftar, "
                       "atau balas HUBUNGI STAF agar dibantu tim kami.")


# ---------------------------------------------------------------- antrean
async def enqueue(org_id: str, conversation_id: str, message_id: str, *, phone: str, lead_id: str = None) -> dict:
    job = {"id": new_id(), "org_id": org_id, "conversation_id": conversation_id, "message_id": message_id,
           "phone": phone, "lead_id": lead_id, "status": "queued", "attempts": 0, "created_at": now_iso()}
    await db.ai_jobs.insert_one(dict(job))
    return job


async def _claim():
    stale = (datetime.now(timezone.utc) - timedelta(minutes=STALE_MIN)).isoformat()
    return await db.ai_jobs.find_one_and_update(
        {"$or": [{"status": "queued"}, {"status": "processing", "locked_at": {"$lt": stale}}], "attempts": {"$lt": MAX_ATTEMPTS}},
        {"$set": {"status": "processing", "locked_at": now_iso()}, "$inc": {"attempts": 1}},
        sort=[("created_at", 1)], projection={"_id": 0}, return_document=True)


async def tick() -> int:
    """Satu putaran worker: proses semua job yang antre. Dipanggil penjadwal tiap 5 detik."""
    n = 0
    await drafts.release_stale_sending()  # draf yang tertahan di `sending` dilepas ke `ready` + peringatan
    while (job := await _claim()):
        try:
            res = await process_job(job)
            await db.ai_jobs.update_one({"id": job["id"]}, {"$set": {"status": "done", "result": res, "done_at": now_iso(),
                                                                      "finished_dt": datetime.now(timezone.utc)}})
        except Exception as e:  # noqa: BLE001
            logger.exception("Job AI %s gagal", job["id"])
            last = job["attempts"] >= MAX_ATTEMPTS
            upd = {"status": "failed" if last else "queued", "error": type(e).__name__}
            if last:
                upd["finished_dt"] = datetime.now(timezone.utc)  # TTL (ai.indexes) membersihkan job selesai
            await db.ai_jobs.update_one({"id": job["id"]}, {"$set": upd})
        n += 1
    return n


def register(scheduler) -> list:
    scheduler.add_job(tick, "interval", seconds=5, id="ai_jobs_worker", max_instances=1, coalesce=True)
    return ["ai_jobs_worker"]


# ---------------------------------------------------------------- bantu
async def _notify_owner(org_id: str, conv: dict, title: str, body: str) -> None:
    if not conv.get("owner"):
        return
    from engine import create_notification
    await create_notification(user_email=conv["owner"], title=title, body=body, type="info",
                              related_entity_type="conversation", related_entity_id=conv["id"], org_id=org_id)


async def _handoff(org_id: str, conv: dict, category: str, reason: str) -> dict:
    label = triage.CATEGORY_INFO.get(category, (category,))[0]
    await drafts.set_label(conv["id"], "needs_sales", reason or label)
    await _notify_owner(org_id, conv, "Percakapan WhatsApp butuh sales", f"{conv.get('contact_name') or conv.get('contact_phone')}: {reason or label}")
    return {"status": "handoff", "category": category, "reason": reason}


async def _ai_conversation(org_id: str, conv: dict, svc_user: dict) -> dict:
    c = await db.ai_conversations.find_one({"org_id": org_id, "channel": "wa", "contact.phone": conv["contact_phone"]}, {"_id": 0})
    return c or await conversations.create(org_id, svc_user["id"], role="sales", channel="wa", title=conv.get("contact_name"),
                                           contact={"phone": conv["contact_phone"], "lead_id": conv.get("lead_id"),
                                                    "conversation_id": conv["id"]})


async def demote_after_negative(org_id: str, conv_id: str) -> bool:
    """Sinyal negatif (sentimen negatif / minta manusia) <24 jam setelah balasan otomatis -> turunkan kategorinya."""
    since = (datetime.now(timezone.utc) - timedelta(hours=24)).isoformat()
    prev = await db.ai_drafts.find_one({"conversation_id": conv_id, "status": "auto_sent", "at": {"$gte": since}},
                                       {"_id": 0}, sort=[("at", -1)])
    return bool(prev) and await accuracy.check_demote(org_id, prev["category"], negative_signal=True)


def _risky(text: str, phone: str) -> list:
    flags = []
    if RISKY.search(text or ""):
        flags.append("janji_atau_diskon")
    if any(d not in re.sub(r"\D", "", phone or "") for d in LONG_DIGITS.findall(text or "")):
        flags.append("angka_panjang_mirip_data_pribadi")
    return flags


async def _generate(ctx: ToolContext, ai_conv_id: str, text: str) -> dict:
    """Jalankan agen peran `sales`; kembalikan {text, basis, actions, error}."""
    basis, actions, err, msg_id, deltas = [], [], None, None, []
    async for ev in run_turn(ctx, ai_conv_id, [{"type": "text", "text": text}]):
        t = ev["type"]
        if t == "step_started" and ev["label"] not in basis:
            basis.append(ev["label"])
        elif t == "action_proposed":
            actions.append(ev["action"]["id"])
        elif t == "text_delta":
            deltas.append(ev["text"])
        elif t == "done":
            msg_id = ev["message_id"]
            if ev.get("stop", "ok") != "ok":  # penolakan/terpotong bukan jawaban: jangan jadi draf, serahkan ke sales
                err = {"refusal": "Permintaan ditolak model", "truncated": "Jawaban AI terpotong"}.get(ev["stop"], ev["stop"])
        elif t == "error":
            err = ev["message"]
    out = ""
    if err:
        return {"text": "", "basis": basis, "actions": actions, "error": err}
    if msg_id:
        m = await db.ai_messages.find_one({"id": msg_id}, {"_id": 0})
        out = "".join(b.get("text", "") for b in (m or {}).get("content") or [] if b.get("type") == "text").strip()
    return {"text": out or "".join(deltas).strip(), "basis": basis, "actions": actions, "error": err}


async def _auto_allowed(org_id: str, conv_id: str, category: str, mode: str, flags: list, actions: list) -> tuple:
    if mode != "auto":
        return False, "mode bukan otomatis"
    if (await config.get_ai_settings(org_id))["effective_mode"] != "live":
        return False, "mode bukan live"  # simulasi / kunci tak terbaca: tidak pernah kirim otomatis ke pelanggan
    if flags or actions:
        return False, "ada penanda risiko/usulan aksi"
    ch = await drafts.last_inbound_channel(conv_id)
    if ch not in drafts.OFFICIAL:
        return False, "kanal bukan resmi"
    conv = await db.conversations.find_one({"id": conv_id}, {"_id": 0})
    if not gw.window_open(conv):
        return False, "jendela 24 jam tertutup"
    if (await budget.budget_state(org_id))["state"] == "stop":
        return False, "anggaran habis"
    ok, why = await accuracy.can_enable_auto(org_id, category)
    return (True, "") if ok else (False, why)


async def _finish(org_id: str, conv: dict, tri: dict, mode: str, text: str, *, basis, flags, actions, with_notice, ai_conv_id,
                  source_message_id: str = None, simulated: bool = False) -> dict:
    cat = tri["category"]
    channel = await drafts.last_inbound_channel(conv["id"])
    flags = list(flags) + (["ada_usulan_aksi"] if actions else [])
    d = await drafts.create(org_id, conv, category=cat, mode=mode, text=text, basis=basis, flags=flags,
                            with_notice=with_notice, channel=channel, ai_conversation_id=ai_conv_id,
                            source_message_id=source_message_id, simulated=simulated)
    ok, why = await _auto_allowed(org_id, conv["id"], cat, mode, flags, actions)
    if ok:  # klaim draf dulu (ready -> sending): job yang diulang setelah galat tidak mengirim balasan kedua
        ok = bool(await db.ai_drafts.find_one_and_update(
            {"id": d["id"], "status": "ready"}, {"$set": {"status": "sending", "sending_at": now_iso(), "auto_attempted": True}}))
        why = "" if ok else "draf sudah diproses"
    if ok:
        try:
            await drafts.dispatch(org_id, conv["id"], text, actor="ai-auto", with_notice=with_notice)
        except Exception as e:  # noqa: BLE001 — tidak dilempar ulang: job tidak diulang, jadi tidak ada kirim kedua
            ok = False
            why = e.message if isinstance(e, drafts.DraftError) else f"Kirim otomatis gagal ({type(e).__name__})."
            if not isinstance(e, drafts.DraftError):
                logger.exception("Kirim otomatis draf %s gagal", d["id"])
            await db.ai_drafts.update_one({"id": d["id"], "status": "sending"},
                                          {"$set": {"status": "ready", "send_error": f"Kirim otomatis tidak terlaksana: {why}"}})
    if ok:
        sampled = await accuracy.maybe_sample(d)
        await db.ai_drafts.update_one({"id": d["id"]}, {"$set": {"status": "auto_sent", "sampled": sampled, "final_text": text,
                                                                  "sent_at": now_iso()}})
        await drafts.set_label(conv["id"], "auto_replied", triage.CATEGORY_INFO[cat][0])
        return {"status": "auto_sent", "draft_id": d["id"], "category": cat, "sampled": sampled}
    await drafts.set_label(conv["id"], "draft_ready", triage.CATEGORY_INFO[cat][0])
    return {"status": "draft", "draft_id": d["id"], "category": cat, "auto_blocked": why}


# ---------------------------------------------------------------- 2d: berkas KPR dari foto (hanya bila opt-in `documents`)
DOCS_ASK = ("Halo, kami bisa membantu memeriksa kelengkapan berkas KPR dari foto yang Anda kirim. Berkas diproses oleh AI "
            "dan disimpan bersama data Anda. Balas YA bila Anda setuju. Abaikan pesan ini bila tidak setuju; foto belum kami proses.")
DOCS_WINDOW = timedelta(hours=24)
DOCS_MAX = 10
MEDIA = ("image", "document")
# Sinyal berkas KPR HANYA niat KPR yang eksplisit. Kata umum (rekening, dokumen, syarat, gaji) sengaja tidak dipakai:
# foto bukti transfer "ke rekening BCA" harus lewat pemilah biasa (tagihan_pembayaran), bukan alur berkas KPR.
KPR_HINT = re.compile(r"(\b|_)(kpr|slip[ _-]?gaji|rekening[ _-]?koran)(\b|_)", re.I)  # keterangan / nama berkas foto itu sendiri
# Pesan lain dalam 24 jam: hanya niat mengirim berkas KPR ("ini berkas KPR saya", "syarat KPR"), bukan sekadar "cicilan KPR".
KPR_DOCS_TALK = re.compile(r"\b(berkas|dokumen|syarat|persyaratan|pengajuan)( untuk)? kpr\b|"
                           r"(\b|_)(slip[ _-]?gaji|rekening[ _-]?koran)(\b|_)", re.I)


def _hinted(m: dict, pattern=KPR_HINT) -> bool:
    return bool(pattern.search(str(m.get("body") or "")) or pattern.search(str((m.get("media") or {}).get("caption") or "")))


async def _kpr_signal(org: str, conv: dict, msg: dict) -> bool:
    """Foto/dokumen masuk ke alur berkas KPR hanya bila ada niat KPR eksplisit: keterangan/nama berkas foto ini, pesan
    masuk lain dalam 24 jam yang menyebut berkas KPR (mis. "ini berkas KPR saya" lalu beberapa foto tanpa keterangan),
    izin dokumen sedang diminta, atau dalam 24 jam terakhir percakapan ini sudah berada di alur berkas KPR."""
    if _hinted(msg):
        return True
    if (await consent.state(org, conv["contact_phone"])).get("pending_optin") == "documents":
        return True
    since = (datetime.now(timezone.utc) - DOCS_WINDOW).isoformat()
    recent = await db.messages.find({"conversation_id": conv["id"], "direction": "in", "created_at": {"$gte": since}},
                                    {"_id": 0, "body": 1, "media": 1}).sort("created_at", -1).limit(DOCS_MAX).to_list(DOCS_MAX)
    if any(_hinted(m, KPR_DOCS_TALK) for m in recent):
        return True
    return bool(await db.ai_kpr_prechecks.find_one({"org_id": org, "conversation_id": conv["id"], "created_at": {"$gte": since}},
                                                   {"_id": 1})
                or await db.ai_drafts.find_one({"conversation_id": conv["id"], "category": "berkas_kpr", "at": {"$gte": since}},
                                               {"_id": 1}))


async def _documents(org: str, conv: dict, job: dict, lead_id, simulated: bool) -> dict:
    """Foto/dokumen masuk: tanpa opt-in -> draf minta izin (berkas tidak diproses); dengan opt-in -> pemeriksaan + draf kekurangan.
    Kiriman beruntun diringkas: hanya job dari berkas TERAKHIR yang memeriksa seluruh berkas 24 jam, dan berkas yang
    semuanya sudah diperiksa tidak diperiksa ulang."""
    phone = conv["contact_phone"]
    cat = "berkas_kpr"
    msg = await db.messages.find_one({"id": job.get("message_id")}, {"_id": 0, "created_at": 1}) or {}
    if msg.get("created_at") and await db.messages.find_one(
            {"conversation_id": conv["id"], "direction": "in", "mtype": {"$in": list(MEDIA)}, "media.file_id": {"$ne": None},
             "created_at": {"$gt": msg["created_at"]}}, {"_id": 1}):
        return {"status": "skipped", "category": cat, "reason": "berkas berikutnya menyusul; diperiksa bersama"}
    channel = await drafts.last_inbound_channel(conv["id"])
    if not (await consent.state(org, phone))["optins"]["documents"]:
        await consent.ask_optin(org, phone, "documents")
        text = (kpr_precheck.SIM_PREFIX if simulated else "") + DOCS_ASK
        d = await drafts.create(org, conv, category=cat, mode="draft", text=text, basis=[accuracy.TEMPLATE_BASIS],
                                flags=[], channel=channel, source_message_id=job.get("message_id"), simulated=simulated)
        await drafts.set_label(conv["id"], "draft_ready", triage.CATEGORY_INFO[cat][0])
        return {"status": "draft", "category": cat, "draft_id": d["id"], "pending_optin": "documents"}
    since = (datetime.now(timezone.utc) - DOCS_WINDOW).isoformat()
    rows = await db.messages.find({"conversation_id": conv["id"], "direction": "in", "mtype": {"$in": list(MEDIA)},
                                   "media.file_id": {"$ne": None}, "created_at": {"$gte": since}}, {"_id": 0, "media": 1}) \
        .sort("created_at", -1).limit(DOCS_MAX).to_list(DOCS_MAX)
    files = [{"file_id": r["media"]["file_id"], "content_type": r["media"].get("mime_type") or ""} for r in reversed(rows)]
    last = (await kpr_precheck.history(org, conversation_id=conv["id"], limit=1) or [None])[0]
    if last and {f["file_id"] for f in files} <= {d.get("file_id") for d in last.get("documents") or []}:
        return {"status": "skipped", "category": cat, "reason": "berkas ini sudah diperiksa", "precheck_id": last["id"]}
    try:
        res = await kpr_precheck.run(org_id=org, files=files, profile="karyawan", lead_id=lead_id, source="wa",
                                     actor="ai-wa", conversation_id=conv["id"])
    except kpr_precheck.PrecheckError as e:
        return await _handoff(org, conv, cat, e.message)
    d = await drafts.create(org, conv, category=cat, mode="draft", text=kpr_precheck.reply_text(res, simulated=simulated),
                            basis=[accuracy.TEMPLATE_BASIS], flags=[], channel=channel,
                            source_message_id=job.get("message_id"), simulated=simulated)
    await drafts.set_label(conv["id"], "draft_ready", triage.CATEGORY_INFO[cat][0])
    return {"status": "draft", "category": cat, "draft_id": d["id"], "precheck_id": res["id"]}


# ---------------------------------------------------------------- pesan suara (Claude tidak bisa mendengar audio; tanpa transkripsi)
VOICE_DRAFT = ("Mohon maaf, asisten kami belum bisa mendengarkan pesan suara. Boleh tuliskan pertanyaannya di sini? "
               "Tim kami juga akan membantu Anda.")
VOICE_FLAG = "pesan_suara"
VOICE_VERIFY_DRAFT = "Demi keamanan data Anda, mohon ketik jawaban verifikasi di sini (jangan lewat pesan suara)."
VOICE_DEBOUNCE = timedelta(minutes=30)
# Transkrip "mirip jawaban verifikasi": >=4 digit beruntun (spasi, titik, koma, strip di antaranya diabaikan) atau
# >=4 kata angka Indonesia berturut-turut (tanda baca diabaikan).
SPOKEN_DIGITS = re.compile(r"\d(?:[\s.,\-]*\d){3,}")
DIGIT_WORDS = frozenset(("nol", "kosong", "satu", "dua", "tiga", "empat", "lima", "enam", "tujuh", "delapan", "sembilan"))


def looks_like_verify_answer(text: str) -> bool:
    if SPOKEN_DIGITS.search(text or ""):
        return True
    run = 0
    for w in re.findall(r"\w+", (text or "").lower()):
        run = run + 1 if w in DIGIT_WORDS else 0
        if run >= 4:
            return True
    return False


async def _voice_note(org: str, conv: dict, job: dict, simulated: bool, budget_stop: bool) -> dict:
    """Pesan suara: tanpa panggilan Claude. Label "Butuh sales · pesan suara"; draf (tidak pernah otomatis) maksimal
    satu per percakapan per 30 menit. Anggaran `stop`: hanya label."""
    await drafts.set_label(conv["id"], "needs_sales", "pesan suara")
    if budget_stop:
        return {"status": "voice_note", "draft": None, "reason": "anggaran habis"}
    since = (datetime.now(timezone.utc) - VOICE_DEBOUNCE).isoformat()
    prev = await db.ai_drafts.find_one({"conversation_id": conv["id"], "flags": VOICE_FLAG, "at": {"$gte": since}}, {"_id": 1})
    if prev:
        return {"status": "voice_note", "draft": None, "reason": "draf pesan suara sudah dibuat <30 menit lalu"}
    notice = None if (await consent.state(org, conv["contact_phone"]))["noticed_at"] else await consent.notice_text(org)
    d = await drafts.create(org, conv, category="sapaan_umum", mode="draft", text=f"{notice}\n\n{VOICE_DRAFT}" if notice else VOICE_DRAFT,
                            basis=[accuracy.TEMPLATE_BASIS], flags=[VOICE_FLAG], with_notice=bool(notice),
                            channel=await drafts.last_inbound_channel(conv["id"]),
                            source_message_id=job.get("message_id"), simulated=simulated)
    return {"status": "voice_note", "draft_id": d["id"]}


async def _voice_verify(org: str, conv: dict, job: dict, pending: dict, simulated: bool) -> dict:
    """Pesan suara yang mirip jawaban verifikasi saat verifikasi tertunda: transkrip tidak ke pemilah/model. Draf templat
    meminta kontak mengetik jawabannya, maksimal satu per percakapan per 30 menit; `ai_pending_verify` tidak diubah."""
    since = (datetime.now(timezone.utc) - VOICE_DEBOUNCE).isoformat()
    if await db.ai_drafts.find_one({"conversation_id": conv["id"], "original_text": VOICE_VERIFY_DRAFT, "at": {"$gte": since}},
                                   {"_id": 1}):
        await drafts.set_label(conv["id"], "needs_sales", "jawaban verifikasi lewat pesan suara")
        return {"status": "voice_verify_pending", "draft": None, "reason": "draf verifikasi suara sudah dibuat <30 menit lalu"}
    tri = {"category": pending["category"], "intent": "", "objections": [], "sentiment": "netral", "confidence": 1.0}
    return await _finish(org, conv, tri, "draft", VOICE_VERIFY_DRAFT, basis=[accuracy.TEMPLATE_BASIS], flags=["dari_pesan_suara"],
                         actions=[], with_notice=False, ai_conv_id=None, source_message_id=job.get("message_id"), simulated=simulated)


# ---------------------------------------------------------------- inti
async def process_job(job: dict) -> dict:
    org = job["org_id"]
    conv = await db.conversations.find_one({"id": job["conversation_id"], "org_id": org}, {"_id": 0})
    if not conv:
        return {"status": "skipped", "reason": "percakapan tidak ada"}
    phone = conv["contact_phone"]
    if job.get("message_id") and await db.ai_drafts.find_one(
            {"conversation_id": conv["id"], "source_message_id": job["message_id"],
             "$or": [{"status": {"$in": ["sending", "auto_sent"]}}, {"auto_attempted": True}]}):
        return {"status": "skipped", "reason": "balasan otomatis untuk pesan ini sudah dikirim"}  # job diulang: jangan kirim dua kali
    msg = await db.messages.find_one({"id": job.get("message_id")}, {"_id": 0}) or {}
    text = job.get("text") or msg.get("body") or ""
    eff = (await config.get_ai_settings(org))["effective_mode"]
    if eff == "off":
        return {"status": "off"}
    simulated = eff != "live"  # simulasi: draf ditandai & tak dihitung akurasi; tanpa verifikasi identitas sungguhan
    if (await consent.state(org, phone))["stopped"]:
        return {"status": "stopped"}  # STOP: tidak ada AI sama sekali
    budget_stop = (await budget.budget_state(org))["state"] == "stop"
    from_voice = False
    if msg.get("mtype") == "audio":
        tx = None if budget_stop else await voice_wa.transcript_for(org, conv, msg)
        if not tx:
            return await _voice_note(org, conv, job, simulated, budget_stop)
        text, from_voice = tx, True  # body pesan tetap "[audio]"; teks hanya untuk draf
    if budget_stop:
        await drafts.set_label(conv["id"], "needs_sales", "Anggaran AI habis")
        return {"status": "budget_stop"}

    lead_id = job.get("lead_id") or conv.get("lead_id")
    is_media = msg.get("mtype") in MEDIA and bool((msg.get("media") or {}).get("file_id"))
    kpr_on = is_media and bool(await ss.get("ai.kpr_precheck_enabled", org_id=org))
    if kpr_on and await _kpr_signal(org, conv, msg):
        return await _documents(org, conv, job, lead_id, simulated)
    pending = conv.get("ai_pending_verify")
    if pending and from_voice and looks_like_verify_answer(text):  # jawaban verifikasi harus diketik; digit tidak ke model
        return await _voice_verify(org, conv, job, pending, simulated)
    if pending and not from_voice and VERIFY_ANSWER.fullmatch(text):  # jawaban verifikasi: 4 digit tidak dikirim ke model
        await db.conversations.update_one({"id": conv["id"]}, {"$set": {"ai_pending_verify": None}})
        if simulated:
            return await _handoff(org, conv, pending["category"], "Jawaban verifikasi masuk saat mode simulasi; verifikasi tidak dijalankan")
        if await identity.check(org, phone, text):
            text, from_voice = pending["text"], bool(pending.get("from_voice"))
            tri = {"category": pending["category"], "intent": "", "objections": [], "sentiment": "netral", "confidence": 1.0}
        elif await identity.is_locked(org, phone):
            return await _handoff(org, conv, "tagihan_pembayaran", "Verifikasi identitas terkunci")
        else:
            await db.conversations.update_one({"id": conv["id"]}, {"$set": {"ai_pending_verify": pending}})
            tri = {"category": pending["category"], "intent": "", "objections": [], "sentiment": "netral", "confidence": 1.0}
            modes = await ss.get("ai.category_modes", org_id=org)
            return await _finish(org, conv, tri, (modes or {}).get(tri["category"], "draft"), DEFAULT_ANSWER_FAIL,
                                 basis=[accuracy.TEMPLATE_BASIS], flags=[], actions=[], with_notice=False, ai_conv_id=None,
                                 source_message_id=job.get("message_id"), simulated=simulated)
    else:
        hist = await db.messages.find({"conversation_id": conv["id"], "id": {"$ne": job.get("message_id")}}, {"_id": 0, "direction": 1, "body": 1}) \
            .sort("created_at", -1).limit(8).to_list(8)
        hist = [{**h, "body": "[jawaban verifikasi disembunyikan]"} if VERIFY_ANSWER.fullmatch(str(h.get("body") or "")) else h
                for h in hist]  # 4 digit NIK tidak pernah ikut ke pemilah
        tri = await triage.classify(org, text, list(reversed(hist)))

    cat = tri["category"]
    if kpr_on and cat == "berkas_kpr":  # pemilah mengenali foto ini sebagai berkas KPR
        return await _documents(org, conv, job, lead_id, simulated)
    await insights.update(org, lead_id, tri, conv, simulated=simulated)
    if tri["sentiment"] == "negatif":  # sinyal negatif setelah balasan otomatis -> turunkan kategorinya
        await demote_after_negative(org, conv["id"])
    if cat in triage.LOCKED:
        return await _handoff(org, conv, cat, triage.CATEGORY_INFO[cat][0])
    mode = ((await ss.get("ai.category_modes", org_id=org)) or {}).get(cat, "draft")
    if mode == "off":
        return {"status": "off_category", "category": cat}
    vflags = ["dari_pesan_suara"] if from_voice else []
    if from_voice and mode == "auto":
        mode = "draft"  # suara tidak pernah terkirim otomatis

    verified = await identity.is_verified(org, phone)
    svc = await internal_api.service_user(org)
    ai_conv = await _ai_conversation(org, conv, svc)
    notice = None if (await consent.state(org, phone))["noticed_at"] else await consent.notice_text(org)

    def prefixed(t: str) -> str:
        return f"{notice}\n\n{t}" if notice else t

    if (cat in PERSONAL or (cat == "berkas_kpr" and KPR_STATUS.search(text))) and not verified:  # tawarkan verifikasi
        if simulated:  # verifikasi identitas sungguhan tidak dimulai dari giliran simulasi
            return await _handoff(org, conv, cat, "Butuh verifikasi identitas (mode simulasi: verifikasi tidak dijalankan)")
        if await identity.is_locked(org, phone):
            return await _handoff(org, conv, cat, "Verifikasi identitas terkunci")
        q = (await identity.start(org, phone))["question"]
        await db.conversations.update_one({"id": conv["id"]}, {"$set": {"ai_pending_verify": {"category": cat, "text": text, "from_voice": from_voice}}})
        return await _finish(org, conv, tri, mode, prefixed(f"Untuk menjaga keamanan data Anda, kami perlu verifikasi dulu. {q}"),
                             basis=[accuracy.TEMPLATE_BASIS], flags=vflags, actions=[], with_notice=bool(notice), ai_conv_id=ai_conv["id"],
                             source_message_id=job.get("message_id"), simulated=simulated)

    ctx = ToolContext(org_id=org, user=svc, token=await internal_api.service_token(org), channel="wa", conversation_id=ai_conv["id"],
                      contact={"phone": phone, "lead_id": lead_id, "buyer_customer_id": await identity.verified_customer_id(org, phone)},
                      verified=verified, role="sales")
    try:  # ringkasan dulu (giliran ini memakai ringkasan terbaru); hanya pelengkap: gagal tidak menggagalkan job
        await summarize.update_wa_summary(ai_conv["id"])
    except Exception:  # noqa: BLE001
        logger.warning("Ringkasan WA gagal", exc_info=True)
    gen = await _generate(ctx, ai_conv["id"], voice_wa.PREFIX + text if from_voice else text)
    if not gen["text"]:
        await drafts.set_label(conv["id"], "needs_sales", "AI belum bisa membuat draf")
        return {"status": "error", "category": cat, "error": gen["error"]}
    return await _finish(org, conv, tri, mode, prefixed(gen["text"]), basis=gen["basis"], flags=vflags + _risky(gen["text"], phone),
                         actions=gen["actions"], with_notice=bool(notice), ai_conv_id=ai_conv["id"],
                         source_message_id=job.get("message_id"), simulated=simulated)
