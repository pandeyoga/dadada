"""Rute suara: staf (Copilot), pembeli (portal), dan pengaturan kunci suara."""
import uuid

import httpx
import pytest
import pytest_asyncio

import settings_store as ss
from ai import budget, config, stt
from ai.settings_defs import KEYS_VOICE
from db import db, ORG_ID as ORG
from tests_ai.test_portal_agent import _buyer

pytestmark = pytest.mark.asyncio
OWNER, SALES, NOPERM = "owner@sipro.co.id", "sales@sipro.co.id", "site@sipro.co.id"
GENERIC = "Fitur suara sedang tidak tersedia. Silakan ketik pertanyaan Anda."
AUDIO = b"\x1aE\xdf\xa3" + b"\x00" * 4000


async def _clean(prior_anthropic):
    for k in KEYS_VOICE + ("mode",):
        await ss.reset(f"ai.{k}", actor="uji", org_id=ORG)
    await ss.set_value("ai.portal_enabled", False, actor="uji", reason="reset", org_id=ORG)
    await ss.reset("ai.budget_idr_month", actor="uji", org_id=ORG)
    await db.channel_accounts.delete_many({"org_id": ORG, "code": {"$in": ["stt", "anthropic"]}})
    if prior_anthropic:
        await db.channel_accounts.insert_one(prior_anthropic)
    await db.ai_usage.delete_many({"org_id": ORG, "context.kind": "stt"})
    await db.ai_budget_alerts.delete_many({"org_id": ORG})
    await db.audit_logs.delete_many({"action": "ai_stt_key_saved"})


@pytest_asyncio.fixture(autouse=True)
async def _restore(app):
    prior = await db.channel_accounts.find_one({"org_id": ORG, "code": "anthropic"})
    await _clean(prior)
    yield
    stt.TRANSPORT = None
    await _clean(prior)


async def _live():
    await ss.set_value("ai.voice_enabled", True, actor="uji", reason="uji", org_id=ORG)
    await config.save_api_key(ORG, "sk-ant-uji", "uji@x")
    await ss.set_value("ai.mode", "live", actor="uji", reason="uji", org_id=ORG)
    await stt.save_key(ORG, "sk-uji-abcd1234", "openai", "uji@x")


def _mock(status=200, body=None):
    def handler(request):
        return httpx.Response(status, json=body if body is not None else {"text": "halo"})
    stt.TRANSPORT = httpx.MockTransport(handler)


def _file():
    return {"file": ("rekaman.webm", AUDIO, "audio/webm;codecs=opus")}


async def test_staff_transcribe_requires_login_and_permission(app, client, login, auth):
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as anon:  # tanpa cookie sesi
        r = await anon.post("/api/ai/voice/transcribe", files=_file())
    assert r.status_code == 401
    r = await client.post("/api/ai/voice/transcribe", files=_file(), headers=auth(await login(NOPERM)))
    assert r.status_code == 403


async def test_staff_transcribe_ok_and_status_flag(client, login, auth):
    await _live()
    _mock()
    tok = await login(SALES)
    r = await client.post("/api/ai/voice/transcribe", files=_file(), data={"duration_ms": "2400"}, headers=auth(tok))
    assert r.status_code == 200, r.text
    assert r.json() == {"data": {"text": "halo", "seconds": 3}}   # max(ceil(2,4 s), ceil(4004 B / 4000))
    st = (await client.get("/api/ai/status", headers=auth(tok))).json()["data"]
    assert st["voice"] == {"available": True, "max_seconds": 60}


async def test_staff_transcribe_unavailable_409(client, login, auth):
    tok = await login(SALES)
    r = await client.post("/api/ai/voice/transcribe", files=_file(), headers=auth(tok))
    assert r.status_code == 409 and r.json()["detail"] == "Fitur suara belum aktif."
    st = (await client.get("/api/ai/status", headers=auth(tok))).json()["data"]
    assert st["voice"]["available"] is False


async def test_stt_key_route_manage_only_audited_masked(client, login, auth):
    body = {"key": "sk-uji-abcd1234", "provider": "openai"}
    r = await client.put("/api/ai/settings/stt-key", json=body, headers=auth(await login(SALES)))
    assert r.status_code == 403
    tok = await login(OWNER)
    r = await client.put("/api/ai/settings/stt-key", json=body, headers=auth(tok))
    assert r.status_code == 200, r.text
    assert r.json()["data"]["key_last4"] == "1234" and r.json()["data"]["has_key"] is True
    s = await client.get("/api/ai/settings", headers=auth(tok))
    assert "sk-uji-abcd1234" not in r.text and "sk-uji-abcd1234" not in s.text
    assert s.json()["data"]["voice"]["key_last4"] == "1234"
    log = await db.audit_logs.find_one({"action": "ai_stt_key_saved"})
    assert log and log["meta"] == {"provider": "openai"} and "abcd1234" not in str(log)
    r = await client.put("/api/ai/settings/stt-key", json={"key": "x", "provider": "azure"}, headers=auth(tok))
    assert r.status_code in (400, 422)
    r = await client.put("/api/ai/settings/stt-key", json={"key": "  ", "provider": "openai"}, headers=auth(tok))
    assert r.status_code == 400


async def test_stt_test_route(client, login, auth):
    tok = await login(OWNER)
    await stt.save_key(ORG, "sk-uji-abcd1234", "openai", "uji@x")
    _mock(200, {"data": []})
    r = await client.post("/api/ai/settings/stt-test", headers=auth(tok))
    assert r.status_code == 200 and r.json()["data"]["ok"] is True
    _mock(401, {})
    r = await client.post("/api/ai/settings/stt-test", headers=auth(tok))
    assert r.json()["data"]["ok"] is False
    s = (await client.get("/api/ai/settings", headers=auth(tok))).json()["data"]
    assert s["voice"]["last_error"]
    r = await client.post("/api/ai/settings/stt-test", headers=auth(await login(SALES)))
    assert r.status_code == 403


async def test_portal_transcribe_guards(client, auth):
    pu, tok, _ = await _buyer("Voice")
    url = "/api/portal/ai/voice/transcribe"
    r = await client.post(url, files=_file(), headers=auth(tok))
    assert r.status_code == 403 and "belum tersedia" in r.json()["detail"]  # agen portal mati
    st = (await client.get("/api/portal/ai/status", headers=auth(tok))).json()["data"]
    assert st["voice"]["available"] is False

    await _live()
    await ss.set_value("ai.portal_enabled", True, actor="uji", reason="uji", org_id=ORG)
    _mock()
    r = await client.post(url, files=_file(), data={"duration_ms": "3000"}, headers=auth(tok))
    assert r.status_code == 200 and r.json()["data"] == {"text": "halo", "seconds": 3}
    st = (await client.get("/api/portal/ai/status", headers=auth(tok))).json()["data"]
    assert st["voice"] == {"available": True, "max_seconds": 60}

    r = await client.post(url, files={"file": ("a.txt", AUDIO, "text/plain")}, headers=auth(tok))
    assert r.status_code == 415 and "tidak didukung" in r.json()["detail"]

    await ss.set_value("ai.budget_idr_month", 0, actor="uji", reason="uji", org_id=ORG)
    r = await client.post(url, files=_file(), headers=auth(tok))
    assert r.status_code == 409 and r.json()["detail"] == GENERIC
    await ss.reset("ai.budget_idr_month", actor="uji", org_id=ORG)

    await client.post("/api/portal/ai/stop", headers=auth(tok))
    r = await client.post(url, files=_file(), headers=auth(tok))
    assert r.status_code == 403 and "berhenti" in r.json()["detail"]
    st = (await client.get("/api/portal/ai/status", headers=auth(tok))).json()["data"]
    assert st["voice"]["available"] is False


async def test_staff_transcribe_large_file_short_claim_too_long(client, login, auth):
    await _live()
    _mock()
    big = {"file": ("rekaman.webm", b"\x1aE\xdf\xa3" + b"\x00" * (10 * 1024 * 1024 - 4), "audio/webm")}
    r = await client.post("/api/ai/voice/transcribe", files=big, data={"duration_ms": "1000"}, headers=auth(await login(SALES)))
    assert r.status_code == 413 and r.json()["detail"] == "Rekaman terlalu panjang (maksimal 60 detik)."


async def _live_without_stt_key():
    await ss.set_value("ai.voice_enabled", True, actor="uji", reason="uji", org_id=ORG)
    await config.save_api_key(ORG, "sk-ant-uji", "uji@x")
    await ss.set_value("ai.mode", "live", actor="uji", reason="uji", org_id=ORG)


async def test_stt_key_route_selects_provider_and_default_model(client, login, auth):
    await _live_without_stt_key()
    tok = await login(OWNER)
    r = await client.put("/api/ai/settings/stt-key", json={"key": "sk-groq-abcd1234", "provider": "groq"}, headers=auth(tok))
    assert r.status_code == 200, r.text
    v = r.json()["data"]
    assert (v["live"], v["reason"], v["provider"], v["model"]) == (True, None, "groq", "whisper-large-v3-turbo")
    s = await config.get_ai_settings(ORG)
    assert (s["stt_provider"], s["stt_model"]) == ("groq", "whisper-large-v3-turbo")


async def test_stt_key_route_keeps_custom_model(client, login, auth):
    await _live_without_stt_key()
    await ss.set_value("ai.stt_model", "whisper-large-v3", actor="uji", reason="uji", org_id=ORG)
    tok = await login(OWNER)
    r = await client.put("/api/ai/settings/stt-key", json={"key": "sk-groq-abcd1234", "provider": "groq"}, headers=auth(tok))
    assert r.status_code == 200, r.text
    s = await config.get_ai_settings(ORG)
    assert (s["stt_provider"], s["stt_model"]) == ("groq", "whisper-large-v3")


async def test_put_settings_rejects_unknown_stt_provider(client, login, auth):
    r = await client.put("/api/ai/settings", json={"stt_provider": "azure"}, headers=auth(await login(OWNER)))
    assert r.status_code == 400 and r.json()["detail"] == "Penyedia suara harus openai atau groq."
    assert (await config.get_ai_settings(ORG))["stt_provider"] == "openai"


async def _usage(client, auth, tok) -> dict:
    r = await client.get("/api/ai/usage", headers=auth(tok))
    assert r.status_code == 200, r.text
    return r.json()["data"]


async def test_usage_by_channel_maps_voice_channels(client, login, auth):
    tok = await login(OWNER)
    before = (await _usage(client, auth, tok))["by_channel"]
    docs = {}
    for ch, secs in (("whatsapp", 6000), ("copilot", 12000), ("portal", 18000)):
        docs[ch] = await budget.record_stt_usage(ORG, model="gpt-4o-mini-transcribe", seconds=secs,
                                                 context={"kind": "stt", "channel": ch, "user_id": "u-ch"})
        assert docs[ch]["cost_idr"] > 0
    after = (await _usage(client, auth, tok))["by_channel"]
    assert after["wa"] - before["wa"] == docs["whatsapp"]["cost_idr"]
    assert after["web"] - before["web"] == docs["copilot"]["cost_idr"]
    assert after["portal"] - before["portal"] == docs["portal"]["cost_idr"]


async def test_reservation_not_in_usage_views(client, login, auth):
    tok = await login(OWNER)
    before = await _usage(client, auth, tok)
    rid = await stt._reserve(ORG, {"kind": "stt", "channel": "copilot", "user_id": "u-res"}, {"user_id": "u-res"}, 5)
    after = await _usage(client, auth, tok)
    assert (after["spent_idr"], after["by_model"], after["by_channel"]) == (before["spent_idr"], before["by_model"], before["by_channel"])
    await stt._release(rid)
