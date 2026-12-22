"""Suara (speech-to-text): kunci penyedia terenkripsi per org dan status ketersediaan."""
import logging
import math
import re
import struct
from datetime import datetime, time

import httpx
from bson import ObjectId

import settings_store as ss
from ai import budget, config
from core_utils import WIB, new_id, now, now_iso
from db import db, ORG_ID

logger = logging.getLogger("estora.ai.stt")

ACCOUNT_CODE = "stt"
PROVIDERS = {"openai": "https://api.openai.com/v1", "groq": "https://api.groq.com/openai/v1"}
DEFAULT_MODELS = {"openai": "gpt-transcribe", "groq": "whisper-large-v3-turbo"}
MAX_BYTES = 10 * 1024 * 1024
TIMEOUT = 30
LIMIT_BYTES_PER_SEC = 24000   # batas durasi tanpa granule ogg: berkas besar tidak bisa mengaku pendek
BILL_BYTES_PER_SEC = 4000     # perkiraan biaya tanpa durasi penyedia: sengaja tinggi (perekam memakai 32 kbps)
TRANSPORT: "httpx.AsyncBaseTransport | None" = None   # diganti di uji
BASE_PROMPT = "Percakapan tentang perumahan: KPR, IPL, BAST, uang muka, akad, serah terima, unit, blok, kavling, cicilan, Estora."
_MIME = {"audio/webm": "audio/webm", "video/webm": "audio/webm", "audio/ogg": "audio/ogg", "application/ogg": "audio/ogg",
         "audio/mp4": "audio/mp4", "audio/x-m4a": "audio/mp4", "audio/m4a": "audio/mp4", "audio/aac": "audio/mp4",
         "audio/mpeg": "audio/mpeg", "audio/mp3": "audio/mpeg", "audio/wav": "audio/wav", "audio/x-wav": "audio/wav",
         "audio/wave": "audio/wav"}
_EXT = {"webm": "audio/webm", "ogg": "audio/ogg", "oga": "audio/ogg", "opus": "audio/ogg", "mp4": "audio/mp4",
        "m4a": "audio/mp4", "mp3": "audio/mpeg", "mpeg": "audio/mpeg", "wav": "audio/wav"}
_FILE_EXT = {"audio/webm": "webm", "audio/ogg": "ogg", "audio/mp4": "mp4", "audio/mpeg": "mp3", "audio/wav": "wav"}
_MESSAGES = {
    "unavailable": (409, "Fitur suara belum aktif."),
    "budget": (409, "Anggaran AI bulan ini sudah habis."),
    "empty": (400, "Rekaman kosong."),
    "too_large": (413, "Rekaman terlalu besar (maksimal 10 MB)."),
    "too_long": (413, "Rekaman terlalu panjang (maksimal {n} detik)."),
    "bad_type": (415, "Format rekaman tidak didukung."),
    "limit": (429, "Batas {n} pesan suara hari ini tercapai. Coba lagi besok."),
    "no_speech": (422, "Suara tidak terdengar. Coba bicara lebih dekat ke mikrofon."),
    "provider_auth": (502, "Kunci layanan suara ditolak penyedia. Periksa di Pengaturan AI."),
    "provider_rate": (502, "Layanan suara sedang sibuk. Coba lagi sebentar lagi."),
    "provider_error": (502, "Layanan suara sedang bermasalah. Coba lagi."),
    "timeout": (502, "Layanan suara terlalu lama merespons. Coba lagi."),
}


class SttError(Exception):
    def __init__(self, kind: str, n: int | None = None):
        self.kind = kind
        self.status, tpl = _MESSAGES[kind]
        self.message = tpl.format(n=n)
        super().__init__(self.message)


async def _row(org_id: str) -> dict:
    return await db.channel_accounts.find_one({"org_id": org_id, "code": ACCOUNT_CODE}, {"_id": 0}) or {}


async def save_key(org_id: str, key: str, provider: str, actor: str) -> None:
    from wa_gateway import encrypt
    key = (key or "").strip()
    if not key:
        raise ValueError("Kunci suara kosong.")
    if provider not in PROVIDERS:
        raise ValueError(f"Penyedia suara tidak dikenal: {provider}")
    ts = now_iso()
    res = await db.channel_accounts.update_one(
        {"org_id": org_id, "code": ACCOUNT_CODE},
        {"$set": {"api_key_enc": encrypt(key), "provider": provider, "updated_by": actor,
                  "updated_at": ts, "key_last4": key[-4:]},
         "$unset": {"last_error": "", "last_error_at": ""},
         "$setOnInsert": {"id": new_id(), "org_id": org_id, "code": ACCOUNT_CODE, "created_at": ts}},
        upsert=True)
    logger.info("Kunci suara (%s) disimpan oleh %s (%s)", provider, actor, "baru" if res.upserted_id else "ganti")
    await _select_provider(org_id, provider, actor)


async def _select_provider(org_id: str, provider: str, actor: str) -> None:
    """Kunci yang disimpan sekaligus memilih penyedianya. Model bawaan penyedia lain diganti bawaan penyedia ini;
    model kustom dibiarkan."""
    s = await config.get_ai_settings(org_id)
    reason = "Kunci suara disimpan"
    if s["stt_provider"] != provider:
        await ss.set_value("ai.stt_provider", provider, actor=actor, reason=reason, org_id=org_id)
    others = {m for p, m in DEFAULT_MODELS.items() if p != provider}
    if s["stt_model"] in others:
        await ss.set_value("ai.stt_model", DEFAULT_MODELS[provider], actor=actor, reason=reason, org_id=org_id)


async def get_key(org_id: str = ORG_ID):
    from wa_gateway import decrypt
    enc = (await _row(org_id)).get("api_key_enc")
    return (decrypt(enc) or None) if enc else None


async def key_info(org_id: str = ORG_ID) -> dict:
    row = await _row(org_id)
    has = bool(row.get("api_key_enc"))
    return {"has_key": has, "key_provider": row.get("provider") if has else None,
            "key_last4": row.get("key_last4") if has else None,
            "last_error": row.get("last_error"), "last_error_at": row.get("last_error_at")}


async def record_key_error(org_id: str, message: str) -> None:
    await db.channel_accounts.update_one(
        {"org_id": org_id, "code": ACCOUNT_CODE},
        {"$set": {"last_error": message, "last_error_at": now_iso()}})


async def availability(org_id: str = ORG_ID) -> dict:
    s = await config.get_ai_settings(org_id)
    info = await key_info(org_id)
    provider = s["stt_provider"]
    if not s["voice_enabled"]:
        reason = "off"
    elif s["effective_mode"] != "live":
        reason = "simulation"
    elif not info["has_key"]:
        reason = "no_key"
    elif info["key_provider"] != provider:
        reason = "key_provider_mismatch"
    else:
        reason = None
    return {"live": reason is None, "reason": reason, "provider": provider, "model": s["stt_model"],
            "max_seconds": s["voice_max_seconds"], **info}


def normalize_mime(content_type: str | None, filename: str | None) -> str | None:
    ct = (content_type or "").split(";")[0].strip().lower()
    if ct and ct != "application/octet-stream":
        return _MIME.get(ct)
    ext = (filename or "").rsplit(".", 1)[-1].lower() if "." in (filename or "") else ""
    return _EXT.get(ext)


def ogg_seconds(data: bytes) -> float | None:
    i = data.rfind(b"OggS")
    if i < 0 or len(data) < i + 14:
        return None
    granule = struct.unpack("<q", data[i + 6:i + 14])[0]
    return granule / 48000 if granule > 0 else None


def _ogg_ceil(data: bytes, mime: str) -> int | None:
    sec = ogg_seconds(data) if mime == "audio/ogg" else None
    return math.ceil(sec) if sec else None


def limit_seconds(data: bytes, mime: str, client_seconds: float | None = None) -> int:
    """Durasi untuk batas `too_long`. Klien tidak bisa memperpendek: ukuran berkas ikut menentukan."""
    sec = _ogg_ceil(data, mime)
    if sec is not None:
        return sec
    return max(math.floor(client_seconds or 0), math.ceil(len(data) / LIMIT_BYTES_PER_SEC))


def billed_seconds(data: bytes, mime: str, client_seconds: float | None = None, *,
                   provider_seconds: float | None = None) -> int:
    """Detik yang dicatat untuk biaya: durasi penyedia, lalu granule ogg, lalu perkiraan tinggi; minimum 1."""
    if provider_seconds is not None:
        return max(1, round(provider_seconds))
    sec = _ogg_ceil(data, mime)
    if sec is not None:
        return max(1, sec)
    return max(1, math.ceil(client_seconds or 0), math.ceil(len(data) / BILL_BYTES_PER_SEC))


async def used_today(org_id: str, *, user_id: str | None = None, contact_phone: str | None = None,
                     upto: ObjectId | None = None) -> int:
    """Rekaman hari ini (WIB), termasuk reservasi yang sedang berjalan. `upto`: hanya yang masuk sampai dokumen itu."""
    start = datetime.combine(now().astimezone(WIB).date(), time.min, tzinfo=WIB).astimezone(now().tzinfo).isoformat()
    q = {"org_id": org_id, "context.kind": "stt", "at": {"$gte": start}}
    if user_id:
        q["context.user_id"] = user_id
    elif contact_phone:
        q["context.contact_phone"] = contact_phone
    else:
        return 0
    if upto is not None:
        q["_id"] = {"$lte": upto}
    return await db.ai_usage.count_documents(q)


async def _reserve(org_id: str, context: dict, who: dict, limit: int) -> str | None:
    """Reservasi dulu, baru hitung: dokumen `reserved` (biaya 0, tanpa `month`) di `ai_usage`. Urutan masuk (ObjectId)
    menentukan siapa yang kebagian jatah; yang melewati batas menghapus reservasinya sendiri."""
    if not any(who.values()):
        return None
    oid, rid = ObjectId(), new_id()
    await db.ai_usage.insert_one({"_id": oid, "id": rid, "org_id": org_id, "reserved": True, "cost_idr": 0,
                                  "at": now_iso(), "context": context})
    if await used_today(org_id, **who, upto=oid) > limit:
        await _release(rid)
        raise SttError("limit", limit)
    return rid


async def _release(rid: str | None) -> None:
    if rid:
        await db.ai_usage.delete_one({"id": rid, "reserved": True})


async def _prompt(org_id: str) -> str:
    try:
        rows = await db.projects.find({"org_id": org_id}, {"_id": 0, "name": 1}).limit(20).to_list(20)
    except Exception:
        return BASE_PROMPT
    out = BASE_PROMPT
    # OpenAI menolak permintaan bila `keywords` memuat <, >, atau ganti baris; nama proyek dibersihkan untuk berjaga-jaga
    names = [" ".join(re.sub(r"[<>]", "", str(r["name"])).split()) for r in rows if r.get("name")]
    if names:
        out = f"{BASE_PROMPT} Proyek: {', '.join(names)}."
    return out[:800]


def _provider_seconds(body: dict) -> float | None:
    usage = body.get("usage")
    if isinstance(usage, dict) and usage.get("type") == "duration" and isinstance(usage.get("seconds"), (int, float)):
        return usage["seconds"]
    if isinstance(body.get("duration"), (int, float)):
        return body["duration"]
    return None


async def transcribe(org_id: str, data: bytes, *, filename: str | None, content_type: str | None, context: dict,
                     client_seconds: float | None = None) -> dict:
    av = await availability(org_id)
    if not av["live"]:
        raise SttError("unavailable")
    if (await budget.budget_state(org_id))["state"] == "stop":
        raise SttError("budget")
    if not data:
        raise SttError("empty")
    if len(data) > MAX_BYTES:
        raise SttError("too_large")
    mime = normalize_mime(content_type, filename)
    if not mime:
        raise SttError("bad_type")
    s = await config.get_ai_settings(org_id)
    wa = context.get("channel") == "whatsapp"
    max_sec = s["voice_wa_max_seconds"] if wa else s["voice_max_seconds"]
    if limit_seconds(data, mime, client_seconds) > max_sec + 2:
        raise SttError("too_long", max_sec)
    key = await get_key(org_id)
    if not key:
        raise SttError("unavailable")
    limit = s["voice_wa_daily_limit"] if wa else s["voice_daily_limit"]
    who = {"contact_phone": context.get("contact_phone")} if wa else {"user_id": context.get("user_id")}
    ctx = {**context, "kind": "stt"}
    rid = await _reserve(org_id, ctx, who, limit)
    try:
        out = await _call(org_id, key, av["provider"], av["model"], data, mime, client_seconds, ctx, rid)
    except BaseException:
        await _release(rid)   # gagal sebelum biaya tercatat: jatah harian dikembalikan
        raise
    if not out["text"]:
        raise SttError("no_speech")
    return out


async def _call(org_id: str, key: str, provider: str, model: str, data: bytes, mime: str,
                client_seconds: float | None, ctx: dict, rid: str | None) -> dict:
    # gpt-transcribe memakai `languages`; menurut dokumentasinya jangan dikirim bersama `language`. Groq memakai `language`.
    lang = {"languages[]": ["id"]} if model.startswith("gpt-transcribe") else {"language": "id"}
    form = {"model": model, **lang, "prompt": await _prompt(org_id),
            "response_format": "json" if model.startswith("gpt-") else "verbose_json"}
    files = {"file": (f"rekaman.{_FILE_EXT[mime]}", data, mime)}
    try:
        async with httpx.AsyncClient(transport=TRANSPORT, timeout=TIMEOUT) as client:
            resp = await client.post(f"{PROVIDERS[provider]}/audio/transcriptions", data=form, files=files,
                                     headers={"Authorization": f"Bearer {key}"})
    except httpx.TimeoutException:
        raise SttError("timeout") from None
    except httpx.HTTPError:
        raise SttError("provider_error") from None
    if resp.status_code in (401, 403):
        await record_key_error(org_id, f"Kunci ditolak penyedia ({resp.status_code}).")
        raise SttError("provider_auth")
    if resp.status_code == 429:
        raise SttError("provider_rate")
    if not 200 <= resp.status_code < 300:
        raise SttError("provider_error")
    try:
        body = resp.json()
        raw_text = body["text"]
    except (ValueError, KeyError, TypeError):
        raise SttError("provider_error") from None
    text = raw_text.strip() if isinstance(raw_text, str) else ""   # null / bukan teks = hening
    seconds = billed_seconds(data, mime, client_seconds, provider_seconds=_provider_seconds(body))
    await budget.record_stt_usage(org_id, model=model, seconds=seconds, context=ctx, reservation_id=rid)
    return {"text": text, "seconds": seconds, "provider": provider, "model": model}


async def test_key(org_id: str) -> dict:
    key = await get_key(org_id)
    if not key:
        return {"ok": False, "message": "Kunci layanan suara belum disimpan."}
    base = PROVIDERS[(await key_info(org_id))["key_provider"] or (await config.get_ai_settings(org_id))["stt_provider"]]
    try:
        async with httpx.AsyncClient(transport=TRANSPORT, timeout=TIMEOUT) as client:
            resp = await client.get(f"{base}/models", headers={"Authorization": f"Bearer {key}"})
    except httpx.HTTPError:
        return {"ok": False, "message": "Layanan suara tidak bisa dihubungi."}
    if resp.status_code == 200:
        return {"ok": True, "message": "Koneksi ke layanan suara berhasil."}
    if resp.status_code in (401, 403):
        await record_key_error(org_id, f"Kunci ditolak penyedia ({resp.status_code}).")
        return {"ok": False, "message": "Kunci ditolak penyedia."}
    return {"ok": False, "message": "Layanan suara tidak bisa dihubungi."}
