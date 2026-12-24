"""Kiriman ulang dari nomor yang SUDAH punya lead (ADR 0018, 0019).

Dulu kiriman kedua dari nomor yang sama dibuang tanpa jejak, dan nomor yang leadnya berasal
dari kanal lain macet di antrean gagal. Sekarang kiriman itu dicatat pada lead yang ada dan
pemiliknya diberi tahu; pengiriman ulang webhook oleh penyedia (retry) tidak menulis apa pun.
Bila leadnya sudah dihapus, kiriman baru membuat lead baru.
"""
import hashlib
import json
import logging

from pymongo.errors import DuplicateKeyError

import attribution as attr
import reference as ref
from core_utils import due_in, new_id, now_iso
from db import db
from engine import add_activity, create_notification, dispatch_pending, emit, lead_source

logger = logging.getLogger("sipro.recapture")

# Isi yang sama dalam jendela ini = retry; sesudahnya = orang yang sama mengirim formulir lagi.
RETRY_WINDOW_DAYS = 7


def _content(payload: dict) -> tuple:
    p = payload or {}
    return tuple(" ".join(str(p.get(k) or "").split()) for k in ("message", "interest"))


async def _history(org_id: str, base: str) -> list:
    """Semua kiriman nomor ini lewat kanal ini, termasuk milik lead yang sudah dihapus."""
    return await db.lead_capture_events.find(
        {"org_id": org_id, "$or": [{"dedup_key": base}, {"dedup_key": {"$gte": f"{base}:", "$lt": f"{base};"}}]},
        {"dedup_key": 1, "lead_id": 1, "created_at": 1, "raw_payload": 1}).to_list(None)


async def _find_lead(org_id: str, phone: str, first: dict):
    """Lead pemilik nomor ini; bila nomornya sudah diganti sales, lead dari tangkapan pertamanya."""
    lead = await db.leads.find_one({"org_id": org_id, "phone": phone}, {"_id": 0}) if phone else None
    if not lead and first:
        lead = await db.leads.find_one({"org_id": org_id, "id": first["lead_id"]}, {"_id": 0})
    return lead


def _same_recently(rows: list, content: tuple):
    """Kiriman berisi sama dalam jendela retry, atau None."""
    cutoff = due_in(days=-RETRY_WINDOW_DAYS)
    return next((r for r in rows if (r.get("created_at") or "") >= cutoff
                 and _content(r.get("raw_payload")) == content), None)


def _is_known(lead: dict, provider: str, rows: list, content: tuple) -> bool:
    """True bila kiriman ini tidak membawa hal baru: retry, atau kosong dari kanal yang sudah tercatat."""
    if (lead.get("first_touch") or {}).get("provider") == provider:
        # Lead ditulis sebelum baris tangkapannya; retry yang datang di sela itu dikenali dari leadnya.
        rows = [*rows, {"lead_id": lead["id"], "created_at": lead.get("created_at"), "raw_payload": {
            "message": lead.get("notes"), "interest": lead.get("interest_unit_type")}}]
    if not any(content):
        return any(r.get("lead_id") == lead["id"] for r in rows)
    return _same_recently(rows, content) is not None


async def _conversation_of(lead: dict, phone: str, ts: str) -> str:
    org_id = lead["org_id"]
    conv = await db.conversations.find_one({"org_id": org_id, "lead_id": lead["id"]}, {"_id": 0, "id": 1},
                                           sort=[("last_message_at", -1)])
    if conv:
        return conv["id"]
    owned = {"lead_id": lead["id"], "owner": lead.get("assigned_to"), "contact_name": lead.get("name"),
             "updated_at": ts}
    conv = await db.conversations.find_one_and_update(
        {"org_id": org_id, "channel": "whatsapp", "contact_phone": phone, "lead_id": None}, {"$set": owned},
        projection={"_id": 0, "id": 1})
    if conv:
        return conv["id"]
    # Formulir bukan pesan WhatsApp, jadi jendela balas 24 jam tidak dibuka.
    conv = {"id": new_id(), "org_id": org_id, "channel": "whatsapp", "contact_phone": phone, "status": "new",
            "mode": "simulation", "unread": 0, "last_message_at": None, "last_direction": None,
            "window_expires_at": None, "created_at": ts, **owned}
    await db.conversations.insert_one(conv)
    return conv["id"]


async def _undo(org_id: str, key: str):
    """Hapus semua catatan satu kiriman supaya percobaan ulang tidak dianggap retry."""
    await db.messages.delete_many({"org_id": org_id, "capture_key": key})
    await db.activities.delete_many({"org_id": org_id, "meta.capture_key": key})
    await db.events.delete_many({"org_id": org_id, "data.capture_key": key})
    await db.lead_capture_events.delete_one({"org_id": org_id, "dedup_key": key})


async def capture_existing(provider: str, payload: dict, *, org_id: str, dispatch: bool = True,
                           allow_recreate: bool = False):
    """Id lead untuk jawaban duplikat (kirimannya dicatat bila baru); None bila lead baru perlu dibuat.

    `allow_recreate`: untuk pemanggil yang sudah menyaring retry sendiri (`wa_contacts`, ADR 0020). Isi yang
    sama pun membuat lead baru bila lead lamanya sudah dihapus."""
    phone, content = payload.get("phone"), _content(payload)
    base = f"{provider}:{phone}"
    rows = await _history(org_id, base)
    first = next((r for r in rows if r["dedup_key"] == base), None)
    lead = await _find_lead(org_id, phone, first)
    if not lead:
        retry = None if allow_recreate else _same_recently(rows, content)
        if retry:  # leadnya sudah dihapus; retry tidak menghidupkannya lagi (ADR 0019)
            return retry["lead_id"]
        if first:  # kunci dasar dipakai lead baru; catatan lead yang dihapus tetap ada
            await db.lead_capture_events.update_one({"_id": first["_id"], "dedup_key": base}, {
                "$set": {"dedup_key": f"{base}:dihapus:{first['_id']}"}})
        return None
    if _is_known(lead, provider, rows, content):
        return lead["id"]
    ts = now_iso()
    source, attribution, campaign = lead_source(provider, payload), attr.build(payload), attr.campaign_of(payload)
    key = f"{base}:{hashlib.sha256(json.dumps(content).encode()).hexdigest()[:32]}:{ts[:10]}"
    try:  # indeks unik (org_id, dedup_key): dari kiriman identik yang bersamaan, hanya satu yang lanjut
        await db.lead_capture_events.insert_one({
            "id": new_id(), "org_id": org_id, "provider": provider, "dedup_key": key, "status": "duplicate",
            "lead_id": lead["id"], "source": source, "campaign": campaign,
            **{k: attribution[k] for k in ("campaign_id", "adset_id", "ad_id", "creative_id", "form_id")},
            "partner_id": payload.get("partner_id"), "attribution": attribution, "raw_payload": payload,
            "created_at": ts})
    except DuplicateKeyError:
        return lead["id"]
    try:
        await _record(lead, provider, payload, key, ts, content=content, touch=attr.touch(
            at=ts, provider=provider, source=source, attribution=attribution, campaign=campaign,
            partner_id=payload.get("partner_id")))
    except Exception:
        await _undo(org_id, key)
        raise
    if dispatch:
        await dispatch_pending()
    return lead["id"]


async def _record(lead: dict, provider: str, payload: dict, key: str, ts: str, *, content: tuple, touch: dict):
    org_id, (message, interest) = lead["org_id"], content
    body = payload["message"] if message else (f"Minat: {interest}" if interest else None)
    ringkas = " · ".join(x for x in (message, f"Minat: {interest}" if interest else "") if x) or "tanpa pesan"
    ringkas = f"Lewat {ref.label_of('lead_source', touch['source'])}: {ringkas}"
    conv_id = None
    if body:
        conv_id = await _conversation_of(lead, payload.get("phone"), ts)
        await db.messages.insert_one({
            "id": new_id(), "org_id": org_id, "conversation_id": conv_id, "direction": "in", "body": body,
            "sender": "contact", "capture_key": key, "created_at": ts})
    await db.leads.update_one({"id": lead["id"], "org_id": org_id}, {"$set": {"last_touch": touch, "updated_at": ts}})
    await add_activity(entity_type="lead", entity_id=lead["id"], type="system", actor="contact", org_id=org_id,
                       body=f"Menghubungi lagi. {ringkas}",
                       meta={"capture_key": key, "provider": provider, "conversation_id": conv_id})
    if conv_id:
        await emit("message.received", "conversation", conv_id, {"body": body, "capture_key": key},
                   org_id=org_id)
    await emit("lead.recaptured", "lead", lead["id"], {"capture_key": key, "summary": ringkas},
               org_id=org_id)
    if conv_id:
        await db.conversations.update_one({"id": conv_id}, {
            "$set": {"last_message_at": ts, "last_direction": "in", "updated_at": ts}, "$inc": {"unread": 1}})


async def _recipients(org_id: str, owner: str) -> list:
    aktif = {"org_id": org_id, "is_active": {"$ne": False}}
    if owner and await db.users.find_one({**aktif, "email": owner}, {"_id": 1}):
        return [owner]
    return [u["email"] async for u in db.users.find({**aktif, "role": "sales_manager"}, {"_id": 0, "email": 1})]


async def on_recaptured(ev: dict):
    """Handler `lead.recaptured`: satu kiriman = satu notifikasi, walaupun dua dispatcher memproses event ini."""
    org_id, data = ev["org_id"], ev.get("data") or {}
    lead = await db.leads.find_one({"id": ev["entity_id"], "org_id": org_id}, {"_id": 0, "name": 1, "assigned_to": 1})
    if not lead:
        return
    capture = {"org_id": org_id, "dedup_key": data.get("capture_key")}
    klaim = await db.lead_capture_events.update_one({**capture, "notified_at": None},
                                                    {"$set": {"notified_at": now_iso()}})
    if not klaim.modified_count:
        return
    try:
        penerima = await _recipients(org_id, lead.get("assigned_to"))
        for email in penerima:
            await create_notification(
                user_email=email, title=f"Lead menghubungi lagi: {lead.get('name') or '(tanpa nama)'}",
                body=(data.get("summary") or "")[:180], type="lead",
                related_entity_type="lead", related_entity_id=ev["entity_id"], org_id=org_id)
    except Exception:
        await db.lead_capture_events.update_one(capture, {"$unset": {"notified_at": ""}})
        raise
    if not penerima:
        logger.warning("Lead %s menghubungi lagi, tetapi pemilik dan manajer sales aktif tidak ada", ev["entity_id"])
