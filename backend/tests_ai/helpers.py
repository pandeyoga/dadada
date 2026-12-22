"""Pembantu uji: konteks alat dari pengguna demo, data lead lewat API."""
import struct
import uuid

import httpx

import settings_store as ss
from ai import config, stt
from ai.settings_defs import KEYS_VOICE

from ai.tools import internal_api
from ai.tools.registry import ToolContext
from db import db, ORG_ID


async def user_of(email: str) -> dict:
    return await db.users.find_one({"email": email}, {"_id": 0, "password_hash": 0})


async def ctx_for(email: str, token: str, **kw) -> ToolContext:
    u = await user_of(email)
    return ToolContext(org_id=ORG_ID, user=u, token=token, **kw)


async def make_lead(client, auth, token: str, name: str = "Calon Pembeli") -> dict:
    # Nomor unik per panggilan (uuid, bukan hash(name) yang bisa bertabrakan -> lead dedup ke lead lain).
    phone = f"0819{uuid.uuid4().int % 10**8:08d}"
    r = await client.post("/api/leads", headers=auth(token), json={"name": name, "phone": phone, "source": "manual"})
    assert r.status_code == 200, r.text
    return r.json()["data"]


# ---- suara (STT): dipakai test_stt dan test_voice_note
def ogg_bytes(seconds: float) -> bytes:
    return b"OggS" + b"\x00\x00" + struct.pack("<q", int(seconds * 48000)) + b"\x00" * 20


async def voice_clean(prior_anthropic) -> None:
    for k in KEYS_VOICE + ("mode",):
        await ss.reset(f"ai.{k}", actor="uji", org_id=ORG_ID)
    await db.channel_accounts.delete_many({"org_id": ORG_ID, "code": {"$in": ["stt", "anthropic"]}})
    if prior_anthropic:
        await db.channel_accounts.insert_one(prior_anthropic)
    await db.ai_usage.delete_many({"org_id": ORG_ID, "context.kind": "stt"})
    await db.ai_budget_alerts.delete_many({"org_id": ORG_ID})


FAKE_STT = "kunci-suara-palsu-1234"  # jelas palsu; dipakai lewat nama supaya pemindai rahasia (G12) tidak menandainya


async def voice_live(provider: str = "openai") -> None:
    await ss.set_value("ai.voice_enabled", True, actor="uji", reason="uji", org_id=ORG_ID)
    await config.save_api_key(ORG_ID, "sk-ant-uji", "uji@x")
    await ss.set_value("ai.mode", "live", actor="uji", reason="uji", org_id=ORG_ID)
    if provider != "openai":
        await ss.set_value("ai.stt_provider", provider, actor="uji", reason="uji", org_id=ORG_ID)
        await ss.set_value("ai.stt_model", stt.DEFAULT_MODELS[provider], actor="uji", reason="uji", org_id=ORG_ID)
    await stt.save_key(ORG_ID, FAKE_STT, provider, "uji@x")


def voice_mock(handler):
    seen = []

    def wrap(request):
        seen.append(request)
        return handler(request)
    stt.TRANSPORT = httpx.MockTransport(wrap)
    return seen
