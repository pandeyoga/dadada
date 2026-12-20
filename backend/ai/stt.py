"""Suara (speech-to-text): kunci penyedia terenkripsi per org dan status ketersediaan."""
import logging

from ai import config
from core_utils import new_id, now_iso
from db import db, ORG_ID

logger = logging.getLogger("estora.ai.stt")

ACCOUNT_CODE = "stt"
PROVIDERS = {"openai": "https://api.openai.com/v1", "groq": "https://api.groq.com/openai/v1"}
DEFAULT_MODELS = {"openai": "gpt-4o-mini-transcribe", "groq": "whisper-large-v3-turbo"}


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
