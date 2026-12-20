"""Pelacakan biaya & anggaran AI. Tarif USD per juta token."""
import logging
from datetime import datetime, timezone

import settings_store as ss
from core_utils import new_id, now_iso
from db import db, ORG_ID

logger = logging.getLogger("estora.ai.budget")

# model -> (input, output, cache_read) USD/MTok. Cache write = 1.25x input (5 menit).
PRICES = {
    "claude-opus-5-5": (4.0, 20.0, 0.20),
    "claude-sonnet-5-5": (2.0, 10.0, 0.10),  # model fallback sisi server
    "claude-haiku-5-5": (0.10, 0.50, 0.01),
}
# Suara (STT): model -> (USD per menit audio, minimum detik yang ditagih)
STT_PRICES: dict[str, tuple[float, int]] = {
    "gpt-4o-mini-transcribe": (0.003, 0),
    "whisper-large-v3-turbo": (0.04 / 60, 10),
}
WARN_PCT, STOP_PCT = 80.0, 100.0
WEB_SEARCH_USD_PER_1000 = 10.0


def cost_usd(model: str, usage: dict) -> float:
    if model not in PRICES:
        logger.warning("Model %r tak dikenal; memakai tarif Opus", model)
    p_in, p_out, p_cr = PRICES.get(model) or PRICES["claude-opus-5-5"]
    u = usage or {}
    web = ((u.get("server_tool_use") or {}).get("web_search_requests") or 0)
    inp = u.get("input_tokens") or 0
    out = u.get("output_tokens") or 0
    cr = u.get("cache_read_input_tokens") or 0
    cw = u.get("cache_creation_input_tokens") or 0
    return (inp * p_in + out * p_out + cr * p_cr + cw * p_in * 1.25) / 1_000_000 + web * WEB_SEARCH_USD_PER_1000 / 1000


def stt_cost_usd(model: str, seconds: float) -> float:
    if model in STT_PRICES:
        per_min, min_sec = STT_PRICES[model]
    else:
        logger.warning("Model suara %r tak dikenal; memakai tarif termahal", model)
        per_min, min_sec = max(p for p, _ in STT_PRICES.values()), 0
    return per_min * max(float(seconds or 0), min_sec) / 60


def _month() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m")


async def record_usage(org_id: str, *, model: str, usage: dict, context: dict) -> dict:
    rate = await ss.get("ai.usd_idr", org_id=org_id)
    usd = cost_usd(model, usage)
    u = usage or {}
    doc = {"id": new_id(), "org_id": org_id, "model": model, "month": _month(),
           "input_tokens": u.get("input_tokens") or 0, "output_tokens": u.get("output_tokens") or 0,
           "cache_read_tokens": u.get("cache_read_input_tokens") or 0,
           "cache_write_tokens": u.get("cache_creation_input_tokens") or 0,
           "cost_usd": usd, "cost_idr": round(usd * rate), "at": now_iso(), "context": context or {}}
    await db.ai_usage.insert_one(dict(doc))
    doc.pop("_id", None)
    await _maybe_warn(org_id)
    return doc


async def record_stt_usage(org_id: str, *, model: str, seconds: float, context: dict,
                           reservation_id: str | None = None) -> dict:
    """Catat biaya suara. `reservation_id`: reservasi jatah harian (ai.stt) diubah jadi dokumen biaya ini."""
    rate = await ss.get("ai.usd_idr", org_id=org_id)
    usd = stt_cost_usd(model, seconds)
    doc = {"id": reservation_id or new_id(), "org_id": org_id, "model": model, "month": _month(),
           "input_tokens": 0, "output_tokens": 0, "cache_read_tokens": 0, "cache_write_tokens": 0,
           "seconds": seconds, "cost_usd": usd, "cost_idr": round(usd * rate), "at": now_iso(),
           "context": context or {}}
    if reservation_id:
        await db.ai_usage.update_one({"id": reservation_id}, {"$set": dict(doc), "$unset": {"reserved": ""}}, upsert=True)
    else:
        await db.ai_usage.insert_one(dict(doc))
    doc.pop("_id", None)
    await _maybe_warn(org_id)
    return doc


async def month_spend_idr(org_id: str = ORG_ID) -> int:
    rows = await db.ai_usage.aggregate([
        {"$match": {"org_id": org_id, "month": _month()}},
        {"$group": {"_id": None, "t": {"$sum": "$cost_idr"}}}]).to_list(1)
    return int(rows[0]["t"]) if rows else 0


async def top_turns(org_id: str, month: str, limit: int = 50) -> list:
    """Giliran AI termahal (semua kanal: Copilot, WA, portal) bulan `month` (YYYY-MM) milik org ini. Pesan tak membawa org_id: gabung via percakapan."""
    rows = await db.ai_messages.aggregate([
        {"$match": {"usage_summary": {"$exists": True}, "created_at": {"$regex": f"^{month}"}}},
        {"$lookup": {"from": "ai_conversations", "localField": "conversation_id", "foreignField": "id", "as": "c"}},
        {"$unwind": "$c"},
        {"$match": {"c.org_id": org_id}},
        {"$sort": {"usage_summary.cost_idr": -1}},
        {"$limit": limit},
        {"$project": {"_id": 0, "conversation_id": 1, "message_id": "$id", "at": "$created_at", "title": "$c.title",
                      "channel": {"$ifNull": ["$c.channel", "web"]}, "u": "$usage_summary"}}]).to_list(limit)
    return [{"conversation_id": r["conversation_id"], "title": r["title"], "message_id": r["message_id"],
             "at": r["at"], "channel": r["channel"], "cost_idr": int(r["u"].get("cost_idr") or 0),
             "calls": r["u"].get("calls") or 0, "input_tokens": r["u"].get("input_tokens") or 0,
             "output_tokens": r["u"].get("output_tokens") or 0} for r in rows]


async def budget_state(org_id: str = ORG_ID) -> dict:
    limit = int(await ss.get("ai.budget_idr_month", org_id=org_id))
    spent = await month_spend_idr(org_id)
    pct = (spent / limit * 100.0) if limit > 0 else 100.0
    state = "stop" if pct >= STOP_PCT else "warn" if pct >= WARN_PCT else "ok"
    return {"state": state, "spent_idr": spent, "limit_idr": limit, "pct": round(pct, 2)}


async def _maybe_warn(org_id: str) -> None:
    st = await budget_state(org_id)
    if st["state"] == "ok":
        return
    month = _month()
    # Klaim atomik: hanya satu pemanggil yang berhasil menyisipkan per org per bulan.
    res = await db.ai_budget_alerts.update_one(
        {"org_id": org_id, "month": month}, {"$setOnInsert": {"id": new_id(), "at": now_iso()}}, upsert=True)
    if res.upserted_id is None:
        return
    from engine import create_notification
    body = (f"Pemakaian AI bulan ini Rp{st['spent_idr']:,} dari anggaran Rp{st['limit_idr']:,} "
            f"({st['pct']:.0f}%).").replace(",", ".")
    async for u in db.users.find({"org_id": org_id, "role": {"$in": ["super_admin", "owner"]},
                                  "is_active": {"$ne": False}}, {"_id": 0, "email": 1}):
        await create_notification(user_email=u["email"], title="Anggaran Estora AI hampir habis",
                                  body=body, type="warning", related_entity_type="ai_budget",
                                  related_entity_id=month, org_id=org_id)
