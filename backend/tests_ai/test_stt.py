"""Suara (STT): setting, kunci terenkripsi, ketersediaan, tarif."""
import asyncio

import httpx
import pytest
import pytest_asyncio

import settings_store as ss
from ai import budget, config, stt
from db import db, ORG_ID as ORG
from tests_ai.helpers import FAKE_STT, ogg_bytes, voice_clean, voice_live, voice_mock


@pytest_asyncio.fixture(autouse=True)
async def _restore(app):
    prior = await db.channel_accounts.find_one({"org_id": ORG, "code": "anthropic"})
    await voice_clean(prior)
    yield
    stt.TRANSPORT = None
    await voice_clean(prior)


async def test_voice_settings_defaults():
    s = await config.get_ai_settings(ORG)
    assert (s["voice_enabled"], s["stt_provider"], s["stt_model"]) == (False, "openai", "gpt-transcribe")
    assert (s["voice_daily_limit"], s["voice_wa_daily_limit"], s["voice_max_seconds"], s["voice_wa_max_seconds"]) == (30, 10, 60, 300)


@pytest.mark.parametrize("old", ["gpt-4o-mini-transcribe", "gpt-4o-mini-transcribe-2025-12-15", "gpt-4o-transcribe", "whisper-1"])
async def test_retired_openai_model_is_replaced(old):
    """OpenAI mematikan model ini 26 Feb 2027; org yang terlanjur menyimpannya pindah tanpa menyentuh Pengaturan."""
    await voice_live("openai")
    await ss.set_value("ai.stt_model", old, actor="uji", reason="uji", org_id=ORG)
    assert (await config.get_ai_settings(ORG))["stt_model"] == "gpt-transcribe"
    seen = voice_mock(lambda r: httpx.Response(200, json={"text": "halo", "usage": {"type": "duration", "seconds": 7}}))
    res = await stt.transcribe(ORG, b"x" * 100, filename=None, content_type="audio/webm", context={"channel": "copilot", "user_id": "u-lama"})
    assert (res["model"], res["seconds"]) == ("gpt-transcribe", 7) and old not in seen[0].read().decode("latin-1")


async def test_retired_model_does_not_follow_to_groq():
    await ss.set_value("ai.stt_model", "gpt-4o-mini-transcribe", actor="uji", reason="uji", org_id=ORG)
    await stt.save_key(ORG, FAKE_STT, "groq", "uji@x")
    assert (await config.get_ai_settings(ORG))["stt_model"] == "whisper-large-v3-turbo"


async def test_prompt_strips_markup_and_newlines_from_project_names():
    await db.projects.insert_one({"id": "p-uji-suara", "org_id": "org-suara-uji", "name": "Griya <Asri>\r\nTahap 2"})
    try:
        out = await stt._prompt("org-suara-uji")
    finally:
        await db.projects.delete_one({"id": "p-uji-suara"})
    assert "Griya Asri Tahap 2" in out and not set("<>\r\n") & set(out)


async def test_save_key_encrypted_and_masked():
    await stt.save_key(ORG, FAKE_STT, "openai", "uji@x")
    row = await db.channel_accounts.find_one({"org_id": ORG, "code": "stt"})
    assert row["api_key_enc"] != FAKE_STT and row["key_last4"] == "1234" and row["provider"] == "openai"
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
    await stt.save_key(ORG, FAKE_STT, "openai", "uji@x")
    a = await stt.availability(ORG)
    assert a["live"] is True and a["reason"] is None and a["provider"] == "openai" and a["max_seconds"] == 60
    await ss.set_value("ai.stt_provider", "groq", actor="uji", reason="uji", org_id=ORG)
    assert (await stt.availability(ORG))["reason"] == "key_provider_mismatch"


async def test_key_error_recorded_and_cleared_by_new_key():
    await stt.save_key(ORG, FAKE_STT, "openai", "uji@x")
    await stt.record_key_error(ORG, "Kunci ditolak penyedia (401).")
    assert (await stt.key_info(ORG))["last_error"] == "Kunci ditolak penyedia (401)."
    await stt.save_key(ORG, "sk-uji-efgh5678", "openai", "uji@x")
    assert (await stt.key_info(ORG))["last_error"] is None


async def test_stt_cost():
    assert budget.stt_cost_usd("gpt-transcribe", 30) == pytest.approx(0.00225)
    assert budget.stt_cost_usd("whisper-large-v3-turbo", 3) == pytest.approx(0.04 / 3600 * 10)   # minimum 10 detik
    assert budget.stt_cost_usd("model-baru", 60) == pytest.approx(0.0045)                      # tarif termahal


async def test_record_stt_usage_counts_in_month_spend():
    before = await budget.month_spend_idr(ORG)
    doc = await budget.record_stt_usage(ORG, model="gpt-transcribe", seconds=120,
                                        context={"kind": "stt", "channel": "copilot", "user_id": "u1"})
    rate = await ss.get("ai.usd_idr", org_id=ORG)
    assert doc["seconds"] == 120 and doc["cost_idr"] == round(0.009 * rate)
    assert await budget.month_spend_idr(ORG) == before + doc["cost_idr"]


COPILOT = {"channel": "copilot", "user_id": "u1"}


async def test_openai_request_shape_and_cost():
    await voice_live("openai")
    seen = voice_mock(lambda r: httpx.Response(200, json={"text": " Halo, unit C-12 masih ada? "}))
    res = await stt.transcribe(ORG, b"x" * 4000, filename="a.webm", content_type="audio/webm;codecs=opus",
                               context={"channel": "copilot", "user_id": "u1"}, client_seconds=4.6)
    req = seen[0]
    assert str(req.url) == "https://api.openai.com/v1/audio/transcriptions"
    assert req.headers["authorization"] == f"Bearer {FAKE_STT}"
    body = req.read().decode("latin-1")
    for f in ('name="model"', "gpt-transcribe", 'name="languages[]"', "\r\n\r\nid\r\n", 'name="response_format"', "\r\n\r\njson\r\n"):
        assert f in body
    assert 'name="language"' not in body   # dokumentasi gpt-transcribe: jangan kirim keduanya
    # tanpa durasi dari penyedia: max(ceil(4,6 detik klien), ceil(4000 B / 4000)) = 5
    assert res == {"text": "Halo, unit C-12 masih ada?", "seconds": 5, "provider": "openai", "model": "gpt-transcribe"}
    u = await db.ai_usage.find_one({"context.kind": "stt", "context.user_id": "u1"})
    assert u["model"] == "gpt-transcribe" and u["seconds"] == 5 and "reserved" not in u


async def test_groq_verbose_json_duration_and_minimum():
    await voice_live("groq")
    seen = voice_mock(lambda r: httpx.Response(200, json={"text": "halo", "duration": 3.2}))
    res = await stt.transcribe(ORG, b"x" * 4000, filename=None, content_type="audio/mp4", context={"channel": "portal", "user_id": "p1"})
    assert str(seen[0].url) == "https://api.groq.com/openai/v1/audio/transcriptions"
    body = seen[0].read().decode("latin-1")
    assert "verbose_json" in body and res["seconds"] == 3
    assert 'name="language"' in body and "languages" not in body   # Groq tetap memakai satu petunjuk bahasa
    u = await db.ai_usage.find_one({"context.user_id": "p1"})
    assert u["cost_usd"] == pytest.approx(0.04 / 3600 * 10)


@pytest.mark.parametrize("ct", ["audio/webm;codecs=opus", "audio/mp4", "audio/ogg; codecs=opus", "video/webm", "audio/x-m4a", "audio/mpeg", "audio/wav"])
def test_mime_with_codecs_accepted(ct):
    assert stt.normalize_mime(ct, None) is not None


async def test_rejections_do_not_call_provider():
    seen = voice_mock(lambda r: httpx.Response(200, json={"text": "x"}))
    with pytest.raises(stt.SttError) as e:
        await stt.transcribe(ORG, b"x", filename=None, content_type="audio/webm", context=COPILOT)
    assert (e.value.kind, e.value.status, e.value.message) == ("unavailable", 409, "Fitur suara belum aktif.")
    await voice_live("openai")
    cases = [(b"", "audio/webm", None, "empty"), (b"x" * (10 * 1024 * 1024 + 1), "audio/webm", None, "too_large"),
             (b"x" * 100, "image/png", None, "bad_type"), (b"x" * 100, "audio/webm", 70.0, "too_long")]
    for data, ct, secs, kind in cases:
        with pytest.raises(stt.SttError) as e:
            await stt.transcribe(ORG, data, filename=None, content_type=ct, context=COPILOT, client_seconds=secs)
        assert e.value.kind == kind
    assert seen == []


async def test_budget_stop_blocks(monkeypatch):
    await voice_live("openai")
    seen = voice_mock(lambda r: httpx.Response(200, json={"text": "x"}))

    async def stop(org_id=ORG):
        return {"state": "stop"}
    monkeypatch.setattr(budget, "budget_state", stop)
    with pytest.raises(stt.SttError) as e:
        await stt.transcribe(ORG, b"x" * 100, filename=None, content_type="audio/webm", context=COPILOT)
    assert (e.value.kind, e.value.status, e.value.message) == ("budget", 409, "Anggaran AI bulan ini sudah habis.")
    assert seen == []


async def test_daily_limit_per_user():
    await voice_live("openai")
    await ss.set_value("ai.voice_daily_limit", 2, actor="uji", reason="uji", org_id=ORG)
    seen = voice_mock(lambda r: httpx.Response(200, json={"text": "halo"}))
    for _ in range(2):
        await stt.transcribe(ORG, b"x" * 100, filename=None, content_type="audio/webm", context={"channel": "copilot", "user_id": "u9"})
    with pytest.raises(stt.SttError) as e:
        await stt.transcribe(ORG, b"x" * 100, filename=None, content_type="audio/webm", context={"channel": "copilot", "user_id": "u9"})
    assert (e.value.kind, e.value.status) == ("limit", 429) and "Batas 2 pesan suara" in e.value.message and len(seen) == 2
    assert await db.ai_usage.count_documents({"context.user_id": "u9"}) == 2   # reservasi yang ditolak dihapus
    await stt.transcribe(ORG, b"x" * 100, filename=None, content_type="audio/webm", context={"channel": "copilot", "user_id": "u10"})


async def test_provider_errors_map_and_cost_nothing():
    await voice_live("openai")
    for status, kind in ((401, "provider_auth"), (429, "provider_rate"), (500, "provider_error")):
        voice_mock(lambda r, s=status: httpx.Response(s, text="rahasia penyedia"))
        with pytest.raises(stt.SttError) as e:
            await stt.transcribe(ORG, b"x" * 100, filename=None, content_type="audio/webm", context=COPILOT)
        assert e.value.kind == kind and e.value.status == 502 and "rahasia" not in e.value.message
        if status == 401:
            assert (await stt.key_info(ORG))["last_error"] == "Kunci ditolak penyedia (401)."

    def boom(request):
        raise httpx.ReadTimeout("lambat", request=request)
    voice_mock(boom)
    with pytest.raises(stt.SttError) as e:
        await stt.transcribe(ORG, b"x" * 100, filename=None, content_type="audio/webm", context=COPILOT)
    assert e.value.kind == "timeout"
    assert await db.ai_usage.count_documents({"context.kind": "stt"}) == 0


async def test_silence_no_speech_but_cost_recorded():
    await voice_live("openai")
    voice_mock(lambda r: httpx.Response(200, json={"text": "   "}))
    with pytest.raises(stt.SttError) as e:
        await stt.transcribe(ORG, b"x" * 100, filename=None, content_type="audio/webm", context={"channel": "copilot", "user_id": "u3"})
    assert e.value.kind == "no_speech" and await db.ai_usage.count_documents({"context.user_id": "u3"}) == 1


def test_limit_and_billed_seconds():
    assert stt.ogg_seconds(ogg_bytes(12.5)) == pytest.approx(12.5)
    # batas: granule ogg bila terbaca; selain itu max(floor(klien), ceil(ukuran / 24000))
    assert stt.limit_seconds(ogg_bytes(12.5), "audio/ogg", 1.0) == 13
    assert stt.limit_seconds(b"x" * 5000, "audio/webm", 7.9) == 7
    assert stt.limit_seconds(b"x" * 5000, "audio/webm") == 1
    assert stt.limit_seconds(b"x" * (10 * 1024 * 1024), "audio/webm", 1.0) == 437
    # biaya: durasi penyedia; lalu granule ogg; lalu max(ceil(klien), ceil(ukuran / 4000)); minimum 1
    assert stt.billed_seconds(b"x" * 40000, "audio/webm", 3.2, provider_seconds=3.2) == 3
    assert stt.billed_seconds(ogg_bytes(12.5), "audio/ogg", 1.0) == 13
    assert stt.billed_seconds(b"x" * 5000, "audio/webm", 7.2) == 8
    assert stt.billed_seconds(b"x" * 40000, "audio/webm", 3.2) == 10
    assert stt.billed_seconds(b"x" * 100, "audio/webm") == 1


async def test_large_file_with_short_claim_too_long():
    await voice_live("openai")
    seen = voice_mock(lambda r: httpx.Response(200, json={"text": "x"}))
    with pytest.raises(stt.SttError) as e:
        await stt.transcribe(ORG, b"x" * (10 * 1024 * 1024), filename=None, content_type="audio/webm", context=COPILOT,
                             client_seconds=1.0)
    assert (e.value.kind, e.value.status) == ("too_long", 413) and seen == []


async def test_honest_minute_accepted_and_billed():
    await voice_live("openai")
    voice_mock(lambda r: httpx.Response(200, json={"text": "halo"}))
    res = await stt.transcribe(ORG, b"x" * 240000, filename=None, content_type="audio/webm",
                               context={"channel": "copilot", "user_id": "u4"}, client_seconds=60.0)
    assert res["seconds"] == 60
    assert (await db.ai_usage.find_one({"context.user_id": "u4"}))["seconds"] == 60


async def test_cost_without_provider_duration_uses_larger_estimate():
    await voice_live("openai")
    voice_mock(lambda r: httpx.Response(200, json={"text": "halo"}))
    big = await stt.transcribe(ORG, b"x" * 40000, filename=None, content_type="audio/webm",
                               context={"channel": "copilot", "user_id": "u5"}, client_seconds=3.2)
    small = await stt.transcribe(ORG, b"x" * 4000, filename=None, content_type="audio/webm",
                                 context={"channel": "copilot", "user_id": "u5"}, client_seconds=7.2)
    assert (big["seconds"], small["seconds"]) == (10, 8)


@pytest.mark.parametrize("text", [None, 123])
async def test_non_string_text_is_no_speech_with_cost(text):
    await voice_live("openai")
    voice_mock(lambda r: httpx.Response(200, json={"text": text}))
    with pytest.raises(stt.SttError) as e:
        await stt.transcribe(ORG, b"x" * 100, filename=None, content_type="audio/webm", context={"channel": "copilot", "user_id": "u6"})
    assert e.value.kind == "no_speech"
    assert await db.ai_usage.count_documents({"context.user_id": "u6", "reserved": {"$exists": False}}) == 1


async def test_concurrent_requests_respect_daily_limit():
    await voice_live("openai")
    await ss.set_value("ai.voice_daily_limit", 2, actor="uji", reason="uji", org_id=ORG)
    seen = voice_mock(lambda r: httpx.Response(200, json={"text": "halo"}))
    ctx = {"channel": "copilot", "user_id": "u7"}
    out = await asyncio.gather(*[stt.transcribe(ORG, b"x" * 100, filename=None, content_type="audio/webm", context=ctx)
                                 for _ in range(3)], return_exceptions=True)
    ok = [r for r in out if isinstance(r, dict)]
    bad = [r for r in out if isinstance(r, stt.SttError)]
    assert len(ok) == 2 and [b.kind for b in bad] == ["limit"] and len(seen) == 2
    assert await db.ai_usage.count_documents({"context.user_id": "u7"}) == 2
    assert await db.ai_usage.count_documents({"context.user_id": "u7", "reserved": True}) == 0


async def test_reservation_costs_nothing_and_is_released():
    await voice_live("openai")
    before = await budget.month_spend_idr(ORG)
    rid = await stt._reserve(ORG, {"channel": "copilot", "user_id": "u8", "kind": "stt"}, {"user_id": "u8"}, 5)
    r = await db.ai_usage.find_one({"id": rid})
    assert r["reserved"] is True and r["cost_idr"] == 0 and "month" not in r
    assert await budget.month_spend_idr(ORG) == before
    assert await stt.used_today(ORG, user_id="u8") == 1
    await stt._release(rid)
    assert await db.ai_usage.count_documents({"context.user_id": "u8"}) == 0


async def test_test_key():
    assert await stt.test_key(ORG) == {"ok": False, "message": "Kunci layanan suara belum disimpan."}
    await voice_live("openai")
    seen = voice_mock(lambda r: httpx.Response(200, json={"data": []}))
    assert await stt.test_key(ORG) == {"ok": True, "message": "Koneksi ke layanan suara berhasil."}
    assert str(seen[0].url) == "https://api.openai.com/v1/models"
    voice_mock(lambda r: httpx.Response(401))
    assert await stt.test_key(ORG) == {"ok": False, "message": "Kunci ditolak penyedia."}
    assert (await stt.key_info(ORG))["last_error"] == "Kunci ditolak penyedia (401)."
    voice_mock(lambda r: httpx.Response(500))
    assert (await stt.test_key(ORG))["message"] == "Layanan suara tidak bisa dihubungi."
