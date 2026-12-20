"""Pesan suara WhatsApp -> teks untuk draf agen. Transkrip disimpan sekali di `messages.media.transcript`."""
import logging

import storage
from ai import stt
from core_utils import now_iso
from db import db

logger = logging.getLogger(__name__)
PREFIX = "[Transkrip otomatis pesan suara, bisa keliru] "
SILENT_KINDS = ("unavailable", "budget")  # tidak ada yang ditulis: bukan salah pesan ini


async def transcript_for(org_id: str, conv: dict, msg: dict) -> str | None:
    media = msg.get("media") or {}
    if media.get("transcript"):
        return media["transcript"]
    file_id = media.get("file_id")
    if not file_id or not (await stt.availability(org_id))["live"]:
        return None  # suara tidak live: berkas tidak dibaca sama sekali
    rec = await db.files.find_one({"id": file_id, "org_id": org_id}, {"_id": 0})
    if not rec:
        return None
    try:
        data, ctype = await storage.get_file_bytes(rec["storage_path"], rec.get("provider"))
    except Exception:  # noqa: BLE001 — berkas tak terbaca: kembali ke perilaku lama
        logger.warning("Pesan suara WA: berkas tidak terbaca", exc_info=True)
        await db.messages.update_one({"id": msg["id"]}, {"$set": {"media.transcript_error": "file_unreadable"}})
        return None
    try:
        out = await stt.transcribe(
            org_id, data, filename=rec.get("original_filename"),
            content_type=media.get("mime_type") or rec.get("content_type") or ctype,
            context={"channel": "whatsapp", "contact_phone": conv["contact_phone"], "message_id": msg["id"]})
    except stt.SttError as e:
        if e.kind not in SILENT_KINDS:
            await db.messages.update_one({"id": msg["id"]}, {"$set": {"media.transcript_error": e.kind}})
        return None
    await db.messages.update_one({"id": msg["id"]}, {"$set": {
        "media.transcript": out["text"], "media.transcript_at": now_iso(), "media.transcript_model": out["model"]}})
    return out["text"]
