"""Suara (STT): setting, kunci terenkripsi, ketersediaan, tarif."""
import struct

import httpx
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
    stt.TRANSPORT = None
    await _clean(prior)


async def _live(provider="openai"):
    await ss.set_value("ai.voice_enabled", True, actor="uji", reason="uji", org_id=ORG)
    await config.save_api_key(ORG, "sk-ant-uji", "uji@x")
    await ss.set_value("ai.mode", "live", actor="uji", reason="uji", org_id=ORG)
    if provider != "openai":
        await ss.set_value("ai.stt_provider", provider, actor="uji", reason="uji", org_id=ORG)
        await ss.set_value("ai.stt_model", stt.DEFAULT_MODELS[provider], actor="uji", reason="uji", org_id=ORG)
    await stt.save_key(ORG, "sk-uji-abcd1234", provider, "uji@x")


def _mock(handler):
    seen = []

    def wrap(request):
        seen.append(request)
        return handler(request)
    stt.TRANSPORT = httpx.MockTransport(wrap)
    return seen


def _ogg(seconds):
    return b"OggS" + b"\x00\x00" + struct.pack("<q", int(seconds * 48000)) + b"\x00" * 20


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


COPILOT = {"channel": "copilot", "user_id": "u1"}


async def test_openai_request_shape_and_cost():
    await _live("openai")
    seen = _mock(lambda r: httpx.Response(200, json={"text": " Halo, unit C-12 masih ada? "}))
    res = await stt.transcribe(ORG, b"x" * 4000, filename="a.webm", content_type="audio/webm;codecs=opus",
                               context={"channel": "copilot", "user_id": "u1"}, client_seconds=4.6)
    req = seen[0]
    assert str(req.url) == "https://api.openai.com/v1/audio/transcriptions"
    assert req.headers["authorization"] == "Bearer sk-uji-abcd1234"
    body = req.read().decode("latin-1")
    for f in ('name="model"', "gpt-4o-mini-transcribe", 'name="language"', "\r\n\r\nid\r\n", 'name="response_format"', "\r\n\r\njson\r\n"):
        assert f in body
    assert res == {"text": "Halo, unit C-12 masih ada?", "seconds": 4, "provider": "openai", "model": "gpt-4o-mini-transcribe"}
    u = await db.ai_usage.find_one({"context.kind": "stt", "context.user_id": "u1"})
    assert u["model"] == "gpt-4o-mini-transcribe" and u["seconds"] == 4


async def test_groq_verbose_json_duration_and_minimum():
    await _live("groq")
    seen = _mock(lambda r: httpx.Response(200, json={"text": "halo", "duration": 3.2}))
    res = await stt.transcribe(ORG, b"x" * 4000, filename=None, content_type="audio/mp4", context={"channel": "portal", "user_id": "p1"})
    assert str(seen[0].url) == "https://api.groq.com/openai/v1/audio/transcriptions"
    assert "verbose_json" in seen[0].read().decode("latin-1") and res["seconds"] == 3
    u = await db.ai_usage.find_one({"context.user_id": "p1"})
    assert u["cost_usd"] == pytest.approx(0.04 / 3600 * 10)


@pytest.mark.parametrize("ct", ["audio/webm;codecs=opus", "audio/mp4", "audio/ogg; codecs=opus", "video/webm", "audio/x-m4a", "audio/mpeg", "audio/wav"])
def test_mime_with_codecs_accepted(ct):
    assert stt.normalize_mime(ct, None) is not None


async def test_rejections_do_not_call_provider():
    seen = _mock(lambda r: httpx.Response(200, json={"text": "x"}))
    with pytest.raises(stt.SttError) as e:
        await stt.transcribe(ORG, b"x", filename=None, content_type="audio/webm", context=COPILOT)
    assert (e.value.kind, e.value.status, e.value.message) == ("unavailable", 409, "Fitur suara belum aktif.")
    await _live("openai")
    cases = [(b"", "audio/webm", None, "empty"), (b"x" * (10 * 1024 * 1024 + 1), "audio/webm", None, "too_large"),
             (b"x" * 100, "image/png", None, "bad_type"), (b"x" * 100, "audio/webm", 70.0, "too_long")]
    for data, ct, secs, kind in cases:
        with pytest.raises(stt.SttError) as e:
            await stt.transcribe(ORG, data, filename=None, content_type=ct, context=COPILOT, client_seconds=secs)
        assert e.value.kind == kind
    assert seen == []


async def test_budget_stop_blocks(monkeypatch):
    await _live("openai")
    seen = _mock(lambda r: httpx.Response(200, json={"text": "x"}))

    async def stop(org_id=ORG):
        return {"state": "stop"}
    monkeypatch.setattr(budget, "budget_state", stop)
    with pytest.raises(stt.SttError) as e:
        await stt.transcribe(ORG, b"x" * 100, filename=None, content_type="audio/webm", context=COPILOT)
    assert (e.value.kind, e.value.status, e.value.message) == ("budget", 409, "Anggaran AI bulan ini sudah habis.")
    assert seen == []


async def test_daily_limit_per_user():
    await _live("openai")
    await ss.set_value("ai.voice_daily_limit", 2, actor="uji", reason="uji", org_id=ORG)
    seen = _mock(lambda r: httpx.Response(200, json={"text": "halo"}))
    for _ in range(2):
        await stt.transcribe(ORG, b"x" * 100, filename=None, content_type="audio/webm", context={"channel": "copilot", "user_id": "u9"})
    with pytest.raises(stt.SttError) as e:
        await stt.transcribe(ORG, b"x" * 100, filename=None, content_type="audio/webm", context={"channel": "copilot", "user_id": "u9"})
    assert (e.value.kind, e.value.status) == ("limit", 429) and "Batas 2 pesan suara" in e.value.message and len(seen) == 2
    await stt.transcribe(ORG, b"x" * 100, filename=None, content_type="audio/webm", context={"channel": "copilot", "user_id": "u10"})


async def test_provider_errors_map_and_cost_nothing():
    await _live("openai")
    for status, kind in ((401, "provider_auth"), (429, "provider_rate"), (500, "provider_error")):
        _mock(lambda r, s=status: httpx.Response(s, text="rahasia penyedia"))
        with pytest.raises(stt.SttError) as e:
            await stt.transcribe(ORG, b"x" * 100, filename=None, content_type="audio/webm", context=COPILOT)
        assert e.value.kind == kind and e.value.status == 502 and "rahasia" not in e.value.message
        if status == 401:
            assert (await stt.key_info(ORG))["last_error"] == "Kunci ditolak penyedia (401)."

    def boom(request):
        raise httpx.ReadTimeout("lambat", request=request)
    _mock(boom)
    with pytest.raises(stt.SttError) as e:
        await stt.transcribe(ORG, b"x" * 100, filename=None, content_type="audio/webm", context=COPILOT)
    assert e.value.kind == "timeout"
    assert await db.ai_usage.count_documents({"context.kind": "stt"}) == 0


async def test_silence_no_speech_but_cost_recorded():
    await _live("openai")
    _mock(lambda r: httpx.Response(200, json={"text": "   "}))
    with pytest.raises(stt.SttError) as e:
        await stt.transcribe(ORG, b"x" * 100, filename=None, content_type="audio/webm", context={"channel": "copilot", "user_id": "u3"})
    assert e.value.kind == "no_speech" and await db.ai_usage.count_documents({"context.user_id": "u3"}) == 1


def test_ogg_seconds_and_estimate():
    assert stt.ogg_seconds(_ogg(12.5)) == pytest.approx(12.5)
    assert stt.estimate_seconds(_ogg(12.5), "audio/ogg") == 13
    assert stt.estimate_seconds(b"x" * 5000, "audio/webm", 7.9) == 7
    assert stt.estimate_seconds(b"x" * 5000, "audio/webm") == 3


async def test_test_key():
    assert await stt.test_key(ORG) == {"ok": False, "message": "Kunci layanan suara belum disimpan."}
    await _live("openai")
    seen = _mock(lambda r: httpx.Response(200, json={"data": []}))
    assert await stt.test_key(ORG) == {"ok": True, "message": "Koneksi ke layanan suara berhasil."}
    assert str(seen[0].url) == "https://api.openai.com/v1/models"
    _mock(lambda r: httpx.Response(401))
    assert await stt.test_key(ORG) == {"ok": False, "message": "Kunci ditolak penyedia."}
    assert (await stt.key_info(ORG))["last_error"] == "Kunci ditolak penyedia (401)."
    _mock(lambda r: httpx.Response(500))
    assert (await stt.test_key(ORG))["message"] == "Layanan suara tidak bisa dihubungi."
