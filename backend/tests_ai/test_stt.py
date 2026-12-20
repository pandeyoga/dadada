"""Suara (STT): setting, kunci terenkripsi, ketersediaan, tarif."""
import pytest
import pytest_asyncio

import settings_store as ss
from ai import budget, config, stt
from ai.settings_defs import KEYS_VOICE
from db import db, ORG_ID as ORG

pytestmark = pytest.mark.asyncio


async def _clean(prior_anthropic):
    for k in KEYS_VOICE + ("mode",):
        await ss.reset(f"ai.{k}", actor="uji", org_id=ORG)
    await db.channel_accounts.delete_many({"org_id": ORG, "code": "stt"})
    await db.channel_accounts.delete_many({"org_id": ORG, "code": "anthropic"})
    if prior_anthropic:
        await db.channel_accounts.insert_one(prior_anthropic)
    await db.ai_usage.delete_many({"org_id": ORG, "context.kind": "stt"})
    await db.ai_budget_alerts.delete_many({"org_id": ORG})


@pytest_asyncio.fixture(autouse=True)
async def _restore(app):
    prior = await db.channel_accounts.find_one({"org_id": ORG, "code": "anthropic"})
    await _clean(prior)
    yield
    await _clean(prior)


async def test_voice_settings_defaults():
    s = await config.get_ai_settings(ORG)
    assert (s["voice_enabled"], s["stt_provider"], s["stt_model"]) == (False, "openai", "gpt-4o-mini-transcribe")
    assert (s["voice_daily_limit"], s["voice_wa_daily_limit"], s["voice_max_seconds"], s["voice_wa_max_seconds"]) == (30, 10, 60, 300)


async def test_save_key_encrypted_and_masked():
    await stt.save_key(ORG, "sk-uji-abcd1234", "openai", "uji@x")
    row = await db.channel_accounts.find_one({"org_id": ORG, "code": "stt"})
    assert row["api_key_enc"] != "sk-uji-abcd1234" and row["key_last4"] == "1234" and row["provider"] == "openai"
    info = await stt.key_info(ORG)
    assert info == {"has_key": True, "key_provider": "openai", "key_last4": "1234", "last_error": None, "last_error_at": None}


async def test_save_key_rejects_empty_and_unknown_provider():
    with pytest.raises(ValueError):
        await stt.save_key(ORG, "  ", "openai", "uji@x")
    with pytest.raises(ValueError):
        await stt.save_key(ORG, "sk-x", "azure", "uji@x")


async def test_availability_matrix():
    assert (await stt.availability(ORG))["reason"] == "off"
    await ss.set_value("ai.voice_enabled", True, actor="uji", reason="uji", org_id=ORG)
    assert (await stt.availability(ORG))["reason"] == "simulation"
    await config.save_api_key(ORG, "sk-ant-uji", "uji@x")
    await ss.set_value("ai.mode", "live", actor="uji", reason="uji", org_id=ORG)
    assert (await stt.availability(ORG))["reason"] == "no_key"
    await stt.save_key(ORG, "sk-uji-abcd1234", "openai", "uji@x")
    a = await stt.availability(ORG)
    assert a["live"] is True and a["reason"] is None and a["provider"] == "openai" and a["max_seconds"] == 60
    await ss.set_value("ai.stt_provider", "groq", actor="uji", reason="uji", org_id=ORG)
    assert (await stt.availability(ORG))["reason"] == "key_provider_mismatch"


async def test_key_error_recorded_and_cleared_by_new_key():
    await stt.save_key(ORG, "sk-uji-abcd1234", "openai", "uji@x")
    await stt.record_key_error(ORG, "Kunci ditolak penyedia (401).")
    assert (await stt.key_info(ORG))["last_error"] == "Kunci ditolak penyedia (401)."
    await stt.save_key(ORG, "sk-uji-efgh5678", "openai", "uji@x")
    assert (await stt.key_info(ORG))["last_error"] is None


async def test_stt_cost():
    assert budget.stt_cost_usd("gpt-4o-mini-transcribe", 30) == pytest.approx(0.0015)
    assert budget.stt_cost_usd("whisper-large-v3-turbo", 3) == pytest.approx(0.04 / 3600 * 10)   # minimum 10 detik
    assert budget.stt_cost_usd("model-baru", 60) == pytest.approx(0.003)                       # tarif termahal


async def test_record_stt_usage_counts_in_month_spend():
    before = await budget.month_spend_idr(ORG)
    doc = await budget.record_stt_usage(ORG, model="gpt-4o-mini-transcribe", seconds=120,
                                        context={"kind": "stt", "channel": "copilot", "user_id": "u1"})
    rate = await ss.get("ai.usd_idr", org_id=ORG)
    assert doc["seconds"] == 120 and doc["cost_idr"] == round(0.006 * rate)
    assert await budget.month_spend_idr(ORG) == before + doc["cost_idr"]
