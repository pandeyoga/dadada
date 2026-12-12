"""Biaya per giliran Copilot: ringkasan di pesan asisten, event done, visibilitas, dan daftar giliran termahal."""
import json

import pytest

import settings_store as ss
from ai import agent, budget, conversations
from ai.client import ClaudeError, set_override
from ai.fake import FakeClaude
from core_utils import new_id, now_iso
from db import db, ORG_ID
from tests_ai.helpers import ctx_for

OWNER, SALES = "owner@sipro.co.id", "sales@sipro.co.id"
U1 = {"input_tokens": 1000, "output_tokens": 200, "cache_read_input_tokens": 5000,
      "server_tool_use": {"web_search_requests": 1}}
U2 = {"input_tokens": 300, "output_tokens": 800, "cache_read_input_tokens": 0}


@pytest.fixture(autouse=True)
def _reset():
    yield
    set_override(None)


def _tu(i, name="cari_unit"):
    return {"type": "tool_use", "id": f"toolu_{i}", "name": name, "input": {}}


async def _run(ctx, text="halo"):
    conv = await conversations.create(ctx.org_id, ctx.user["id"], role="copilot")
    ctx.conversation_id = conv["id"]
    return conv, [e async for e in agent.run_turn(ctx, conv["id"], [{"type": "text", "text": text}])]


async def _idr(*pairs):
    rate = await ss.get("ai.usd_idr", org_id=ORG_ID)
    return round(sum(budget.cost_usd(m, u) for m, u in pairs) * rate)


async def test_two_calls_sum_and_stored_on_final_message(login):
    ctx = await ctx_for(OWNER, await login(OWNER))
    set_override(FakeClaude([
        {"content": [_tu(1)], "stop_reason": "tool_use", "usage": U1},
        {"content": [{"type": "text", "text": "Selesai."}], "usage": U2}]))
    conv, ev = await _run(ctx)
    model = "claude-opus-5-5"
    done = ev[-1]
    assert done["type"] == "done"
    expect = await _idr((model, U1), (model, U2))
    s = done["usage"]
    assert s == {"calls": 2, "input_tokens": 1300, "output_tokens": 1000, "cache_read_tokens": 5000,
                 "web_searches": 1, "cost_idr": expect} and expect > 0
    stored = await db.ai_messages.find_one({"id": done["message_id"]})
    assert stored["usage_summary"] == s and stored["role"] == "assistant"
    # hanya pesan akhir yang membawa ringkasan
    n = await db.ai_messages.count_documents({"conversation_id": conv["id"], "usage_summary": {"$exists": True}})
    assert n == 1


async def test_fallback_model_priced_at_answering_model_rate(login):
    ctx = await ctx_for(OWNER, await login(OWNER))
    set_override(FakeClaude([{"content": [{"type": "text", "text": "ok"}], "usage": U2, "model": "claude-sonnet-5-5"}]))
    _, ev = await _run(ctx)
    sonnet = await _idr(("claude-sonnet-5-5", U2))
    opus = await _idr(("claude-opus-5-5", U2))
    assert sonnet != opus and ev[-1]["usage"]["cost_idr"] == sonnet


async def test_refusal_done_carries_summary(login):
    ctx = await ctx_for(OWNER, await login(OWNER))
    set_override(FakeClaude([{"content": [], "stop_reason": "refusal", "usage": U2}]))
    _, ev = await _run(ctx)
    d = ev[-1]
    assert d["stop"] == "refusal" and d["usage"]["calls"] == 1 and d["usage"]["cost_idr"] > 0
    stored = await db.ai_messages.find_one({"id": d["message_id"]})
    assert stored["usage_summary"] == d["usage"]


async def _sse(client, auth, tok, cid):
    r = await client.post(f"/api/ai/conversations/{cid}/messages", headers=auth(tok), json={"text": "tanya"})
    assert r.status_code == 200, r.text
    return [json.loads(b[6:]) for b in r.text.split("\n\n") if b.startswith("data: ")]


async def _conv(client, auth, tok):
    return (await client.post("/api/ai/conversations", headers=auth(tok), json={"role": "copilot"})).json()["data"]["id"]


async def test_cost_hidden_from_non_manager_visible_to_manager(client, login, auth):
    for email, sees in ((OWNER, True), (SALES, False)):
        tok = await login(email)
        set_override(FakeClaude([{"content": [{"type": "text", "text": "Jawab."}], "usage": U2}]))
        cid = await _conv(client, auth, tok)
        done = (await _sse(client, auth, tok, cid))[-1]
        assert done["type"] == "done"
        c = (await client.get(f"/api/ai/conversations/{cid}", headers=auth(tok))).json()["data"]
        msg = c["messages"][-1]
        if sees:
            assert done["usage"]["cost_idr"] > 0 and msg["usage_summary"]["cost_idr"] == done["usage"]["cost_idr"]
        else:
            assert "usage" not in done and "usage_summary" not in msg
            assert "cost_idr" not in json.dumps(c) and "usage_summary" not in json.dumps(c)
        # biaya tetap tersimpan di backend
        assert await db.ai_messages.find_one({"conversation_id": cid, "usage_summary": {"$exists": True}})


async def test_usage_turns_sorted_org_scoped_and_limited(client, login, auth):
    month = "2031-03"
    own = await db.users.find_one({"email": OWNER})
    own_c, other_c = new_id(), new_id()
    for cid, org, title in ((own_c, ORG_ID, "Milik kita"), (other_c, "org-lain", "Org lain")):
        await db.ai_conversations.insert_one({"id": cid, "org_id": org, "owner_id": own["id"], "role": "copilot",
                                              "channel": "web", "title": title, "created_at": now_iso()})
    rows = [(own_c, 100), (own_c, 900), (own_c, 500), (other_c, 99999)]
    for cid, cost in rows:
        await db.ai_messages.insert_one({
            "id": new_id(), "conversation_id": cid, "role": "assistant", "content": [], "seq": 1,
            "created_at": f"{month}-10T01:00:00+00:00",
            "usage_summary": {"calls": 2, "input_tokens": 10, "output_tokens": 20, "cache_read_tokens": 0,
                              "web_searches": 0, "cost_idr": cost}})
    await db.ai_messages.insert_one({"id": new_id(), "conversation_id": own_c, "role": "assistant", "content": [], "seq": 2,
                                     "created_at": "2031-04-01T00:00:00+00:00",
                                     "usage_summary": {"calls": 1, "cost_idr": 7777}})
    tok = await login(OWNER)
    r = await client.get(f"/api/ai/usage?month={month}&detail=turns", headers=auth(tok))
    assert r.status_code == 200, r.text
    turns = r.json()["data"]["turns"]
    assert [t["cost_idr"] for t in turns] == [900, 500, 100]
    t = turns[0]
    assert t["conversation_id"] == own_c and t["title"] == "Milik kita" and t["calls"] == 2
    assert t["channel"] == "web" and t["input_tokens"] == 10 and t["output_tokens"] == 20 and t["at"] and t["message_id"]
    r = await client.get(f"/api/ai/usage?month={month}&detail=turns&limit=2", headers=auth(tok))
    assert [t["cost_idr"] for t in r.json()["data"]["turns"]] == [900, 500]
    for bad in (0, 101):
        assert (await client.get(f"/api/ai/usage?detail=turns&limit={bad}", headers=auth(tok))).status_code in (400, 422)
    # tanpa detail: bentuk lama tanpa turns; non-manager ditolak
    assert "turns" not in (await client.get("/api/ai/usage", headers=auth(tok))).json()["data"]
    stok = await login(SALES)
    assert (await client.get(f"/api/ai/usage?detail=turns", headers=auth(stok))).status_code == 403
    await db.ai_messages.delete_many({"conversation_id": {"$in": [own_c, other_c]}})
    await db.ai_conversations.delete_many({"id": {"$in": [own_c, other_c]}})


async def test_error_after_successful_call_still_stores_cost(login):
    ctx = await ctx_for(OWNER, await login(OWNER))
    set_override(FakeClaude([{"content": [_tu(1)], "stop_reason": "tool_use", "usage": U1}, ClaudeError("overloaded", "x")]))
    conv, ev = await _run(ctx)
    assert ev[-1]["type"] == "error" and "usage" not in ev[-1] and "cost_idr" not in json.dumps(ev)
    last = await db.ai_messages.find_one({"conversation_id": conv["id"], "role": "assistant"}, sort=[("seq", -1)])
    assert last["usage_summary"]["calls"] == 1
    assert last["usage_summary"]["cost_idr"] == await _idr(("claude-opus-5-5", U1))
