import pytest

from ai import agent, budget, conversations
from ai.client import set_override
from ai.fake import FakeClaude
from db import db
from tests_ai.helpers import ctx_for


@pytest.fixture(autouse=True)
def _reset():
    yield
    set_override(None)


def _tu(i, name, inp=None):
    return {"type": "tool_use", "id": f"toolu_{i}", "name": name, "input": inp or {}}


async def _run(ctx, text="halo"):
    conv = await conversations.create(ctx.org_id, ctx.user["id"], role="copilot")
    ctx.conversation_id = conv["id"]
    return conv, [e async for e in agent.run_turn(ctx, conv["id"], [{"type": "text", "text": text}])]


async def test_parallel_tool_results_single_message(login):
    ctx = await ctx_for("owner@sipro.co.id", await login("owner@sipro.co.id"))
    fake = FakeClaude([
        {"content": [_tu(1, "cari_unit"), _tu(2, "daftar_harga"), _tu(3, "tidak_ada")], "stop_reason": "tool_use"},
        {"content": [{"type": "text", "text": "Selesai."}]}])
    set_override(fake)
    _, ev = await _run(ctx)
    last = fake.calls[1]["messages"][-1]
    assert last["role"] == "user" and [b["tool_use_id"] for b in last["content"]] == ["toolu_1", "toolu_2", "toolu_3"]
    assert last["content"][2].get("is_error") is True and not last["content"][0].get("is_error")
    kinds = [e["type"] for e in ev]
    assert kinds.count("step_started") == 3 and kinds.count("step_done") == 3 and kinds[-1] == "done"
    sent = fake.calls[0]["tools"]
    assert sum(1 for t in sent if t.get("strict")) <= 20  # batas API: maks 20 alat strict


async def test_thinking_blocks_round_trip_unchanged(login):
    ctx = await ctx_for("owner@sipro.co.id", await login("owner@sipro.co.id"))
    content = [{"type": "thinking", "thinking": "mikir", "signature": "sig=="}, _tu(1, "cari_unit")]
    fake = FakeClaude([{"content": content, "stop_reason": "tool_use"}, {"content": [{"type": "text", "text": "ok"}]}])
    set_override(fake)
    conv, _ = await _run(ctx)
    # giliran yang sama: blok dikirim ulang apa adanya, dengan system & tools yang identik di setiap putaran
    assert fake.calls[1]["messages"][1] == {"role": "assistant", "content": content}
    assert fake.calls[1]["tools"] is fake.calls[0]["tools"] and fake.calls[1]["system"] == fake.calls[0]["system"]
    stored = await db.ai_messages.find_one({"conversation_id": conv["id"], "role": "assistant"}, sort=[("seq", 1)])
    assert stored["content"] == content  # tersimpan utuh
    # giliran berikutnya: thinking giliran lama dibuang secara deterministik (tool_use & hasilnya tetap)
    nxt = FakeClaude([{"content": [{"type": "text", "text": "lagi"}]}])
    set_override(nxt)
    [e async for e in agent.run_turn(ctx, conv["id"], [{"type": "text", "text": "lanjut"}])]
    sent = nxt.calls[0]["messages"]
    assert sent[1] == {"role": "assistant", "content": [_tu(1, "cari_unit")]}
    assert not any(b.get("type") in ("thinking", "redacted_thinking") for m in sent for b in m["content"] if isinstance(b, dict))


async def test_orphan_tool_use_repaired_and_persisted(login):
    """Hentikan saat langkah alat berjalan: tool_use tanpa tool_result -> hasil sintetis is_error yang disimpan."""
    ctx = await ctx_for("owner@sipro.co.id", await login("owner@sipro.co.id"))
    conv = await conversations.create(ctx.org_id, ctx.user["id"], role="copilot")
    await conversations.append(conv["id"], {"role": "user", "content": [{"type": "text", "text": "cek stok"}]})
    await conversations.append(conv["id"], {"role": "assistant", "content": [_tu(9, "cari_unit")]})
    fake = FakeClaude([{"content": [{"type": "text", "text": "ok"}]}])
    set_override(fake)
    ev = [e async for e in agent.run_turn(ctx, conv["id"], [{"type": "text", "text": "lagi"}])]
    assert ev[-1]["type"] == "done"
    nxt = fake.calls[0]["messages"][2]
    assert nxt["role"] == "user" and nxt["content"][0]["type"] == "tool_result"
    assert nxt["content"][0]["tool_use_id"] == "toolu_9" and nxt["content"][0]["is_error"] is True
    assert nxt["content"][-1]["text"] == "lagi"
    again = await conversations.history_for_api(conv["id"])  # tersimpan: riwayat sama persis di giliran berikutnya
    assert again[2]["content"] == nxt["content"]


async def test_refusal_message(login):
    ctx = await ctx_for("owner@sipro.co.id", await login("owner@sipro.co.id"))
    set_override(FakeClaude([{"content": [], "stop_reason": "refusal"}]))
    _, ev = await _run(ctx)
    assert ev[0] == {"type": "text_delta", "text": "Permintaan ini tidak bisa saya bantu."} and ev[-1]["type"] == "done"


async def test_budget_stop_applies_to_any_persona(login, monkeypatch):
    """Peran percakapan dari klien (mis. 'sales') tidak bisa melewati batas anggaran."""
    async def stop(org_id=None):
        return {"state": "stop", "spent_idr": 1, "limit_idr": 1, "pct": 100}
    monkeypatch.setattr(budget, "budget_state", stop)
    fake = FakeClaude([{"content": [{"type": "text", "text": "ok"}]}])
    set_override(fake)
    mgr = await ctx_for("manager@sipro.co.id", await login("manager@sipro.co.id"), role="sales")
    _, ev = await _run(mgr)
    assert [e["type"] for e in ev] == ["error"] and "anggaran" in ev[0]["message"].lower() and not fake.calls


async def test_budget_stop_blocks_non_owner(login, monkeypatch):
    async def stop(org_id=None):
        return {"state": "stop", "spent_idr": 1, "limit_idr": 1, "pct": 100}
    monkeypatch.setattr(budget, "budget_state", stop)
    fake = FakeClaude([{"content": [{"type": "text", "text": "ok"}]}])
    set_override(fake)
    mgr = await ctx_for("manager@sipro.co.id", await login("manager@sipro.co.id"))
    _, ev = await _run(mgr)
    assert [e["type"] for e in ev] == ["error"] and "anggaran" in ev[0]["message"].lower() and not fake.calls
    owner = await ctx_for("owner@sipro.co.id", await login("owner@sipro.co.id"))
    _, ev = await _run(owner)
    assert ev[-1]["type"] == "done"


# ---------------------------------------------------------------- batas langkah Copilot (Task 3)
LIMIT_NOTE_START = "Batas langkah untuk pertanyaan ini tercapai."


def _tool_loop(n, final_text="Ringkasan dari data yang ada."):
    """n putaran alat, lalu jawaban teks."""
    script = [{"content": [_tu(i, "cari_unit")], "stop_reason": "tool_use", "usage": {"input_tokens": 100, "output_tokens": 10}}
              for i in range(1, n + 1)]
    return script + [{"content": [{"type": "text", "text": final_text}], "usage": {"input_tokens": 100, "output_tokens": 10}}]


async def _set_rounds(n):
    import settings_store as ss
    from db import ORG_ID
    await ss.set_value("ai.copilot_max_tool_rounds", n, actor="uji", reason="uji", org_id=ORG_ID)


async def test_tool_round_limit_default_final_call_without_tools_use(login):
    ctx = await ctx_for("owner@sipro.co.id", await login("owner@sipro.co.id"))
    fake = FakeClaude(_tool_loop(6))
    set_override(fake)
    conv, ev = await _run(ctx)
    assert len(fake.calls) == 7  # 6 putaran alat + 1 panggilan akhir
    assert [c.get("tool_choice") for c in fake.calls[:6]] == [None] * 6
    assert fake.calls[6]["tool_choice"] == {"type": "none"}
    assert ev[-1]["type"] == "done" and ev[-1]["stop"] == "ok" and not any(e["type"] == "error" for e in ev)
    assert sum(1 for e in ev if e["type"] == "step_done") == 6
    # system & tools identik (preserved-thinking), tidak ada alat dilepas
    assert all(c["tools"] == fake.calls[0]["tools"] and c["system"] == fake.calls[0]["system"] for c in fake.calls)
    assert fake.calls[6]["tools"]
    # catatan batas: teks SETELAH tool_result di pesan user terakhir
    last = fake.calls[6]["messages"][-1]
    assert last["role"] == "user"
    assert [b["type"] for b in last["content"]] == ["tool_result", "text"]
    assert last["content"][1]["text"].startswith(LIMIT_NOTE_START)
    # panggilan sebelum batas tidak membawa catatan
    assert [b["type"] for b in fake.calls[5]["messages"][-1]["content"]] == ["tool_result"]
    # tersimpan, bendera tingkat-pesan di luar content; tidak bocor ke API
    stored = [m for m in (await conversations.get(conv["id"], None))["messages"] if m.get("limit_note")]
    assert len(stored) == 1 and [b["type"] for b in stored[0]["content"]] == ["tool_result", "text"]
    hist = await conversations.history_for_api(conv["id"])
    assert all(set(m) == {"role", "content"} for m in hist)
    # bukan gelembung pengguna di UI
    from ai import api_views
    ui = await api_views.ui_messages((await conversations.get(conv["id"], None))["messages"])
    assert [m["role"] for m in ui] == ["user", "assistant"]
    assert "Batas langkah" not in ui[0]["text"] and ui[1]["text"] == "Ringkasan dari data yang ada."
    # biaya panggilan akhir ikut dihitung (7 panggilan)
    assert ev[-1]["usage"]["calls"] == 7 and ev[-1]["usage"]["input_tokens"] == 700


async def test_tool_round_limit_follows_setting(login):
    ctx = await ctx_for("owner@sipro.co.id", await login("owner@sipro.co.id"))
    await _set_rounds(3)
    try:
        fake = FakeClaude(_tool_loop(3))
        set_override(fake)
        _, ev = await _run(ctx)
        assert len(fake.calls) == 4 and fake.calls[3]["tool_choice"] == {"type": "none"}
        assert fake.calls[2].get("tool_choice") is None
        assert ev[-1]["type"] == "done"
    finally:
        await _set_rounds(6)


async def test_tool_round_limit_rejects_out_of_range():
    import settings_store as ss
    from db import ORG_ID
    for bad in (1, 13):
        with pytest.raises(ValueError):
            await ss.set_value("ai.copilot_max_tool_rounds", bad, actor="uji", reason="uji", org_id=ORG_ID)
    from ai import config
    assert (await config.get_ai_settings(ORG_ID))["copilot_max_tool_rounds"] == 6


async def test_tool_round_limit_final_call_still_tool_use_ends_cleanly(login):
    ctx = await ctx_for("owner@sipro.co.id", await login("owner@sipro.co.id"))
    await _set_rounds(2)
    try:
        script = [{"content": [_tu(i, "cari_unit")], "stop_reason": "tool_use"} for i in range(1, 4)]
        fake = FakeClaude(script)
        set_override(fake)
        conv, ev = await _run(ctx)
        assert len(fake.calls) == 3 and fake.calls[2]["tool_choice"] == {"type": "none"}
        assert ev[-1]["type"] == "done" and ev[-1]["stop"] == "ok" and not any(e["type"] == "error" for e in ev)
        assert sum(1 for e in ev if e["type"] == "step_done") == 2  # tool_use terakhir tidak dijalankan
        from ai.conversations import _orphans
        raw = await db.ai_messages.find({"conversation_id": conv["id"]}, {"_id": 0}).sort("seq", 1).to_list(500)
        assert not _orphans(raw)  # pesan TERSIMPAN (sebelum perbaikan riwayat) tak punya tool_use yatim
        assert not any(m.get("repaired") for m in raw)
        hist = await conversations.history_for_api(conv["id"])
        assert hist[-1]["role"] == "assistant" and hist[-1]["content"][-1]["type"] == "text"
        assert "persempit" in hist[-1]["content"][-1]["text"]
    finally:
        await _set_rounds(6)


async def test_tool_round_limit_not_applied_to_wa(login):
    ctx = await ctx_for("owner@sipro.co.id", await login("owner@sipro.co.id"))
    ctx.channel = "wa"
    fake = FakeClaude(_tool_loop(8))
    set_override(fake)
    _, ev = await _run(ctx)
    assert len(fake.calls) == 9 and all(c.get("tool_choice") is None for c in fake.calls)
    assert ev[-1]["type"] == "done"


async def test_pause_turn_does_not_count_toward_limit(login):
    ctx = await ctx_for("owner@sipro.co.id", await login("owner@sipro.co.id"))
    await _set_rounds(2)
    try:
        script = [{"content": [{"type": "text", "text": "..."}], "stop_reason": "pause_turn"},
                  {"content": [_tu(1, "cari_unit")], "stop_reason": "tool_use"},
                  {"content": [{"type": "text", "text": "..."}], "stop_reason": "pause_turn"},
                  {"content": [_tu(2, "cari_unit")], "stop_reason": "tool_use"},
                  {"content": [{"type": "text", "text": "selesai"}]}]
        for s in script:
            s.pop("stop_stop", None)
        fake = FakeClaude(script)
        set_override(fake)
        _, ev = await _run(ctx)
        assert len(fake.calls) == 5
        assert [c.get("tool_choice") for c in fake.calls] == [None, None, None, None, {"type": "none"}]
        assert ev[-1]["type"] == "done"
    finally:
        await _set_rounds(6)


async def test_limit_note_not_carried_after_failed_final_call(login):
    from ai.client import ClaudeError
    ctx = await ctx_for("owner@sipro.co.id", await login("owner@sipro.co.id"))
    await _set_rounds(2)
    try:
        set_override(FakeClaude(_tool_loop(2)[:2] + [ClaudeError("overloaded")]))
        conv, ev = await _run(ctx)
        assert ev[-1]["type"] == "error"
        nxt = FakeClaude([{"content": [{"type": "text", "text": "jawab"}]}])
        set_override(nxt)
        [e async for e in agent.run_turn(ctx, conv["id"], [{"type": "text", "text": "ulang"}])]
        sent = nxt.calls[0]["messages"]
        assert not any(b.get("type") == "text" and LIMIT_NOTE_START in b["text"] for m in sent for b in m["content"])
        assert sent[-1]["content"][-1]["text"] == "ulang"
        assert sent[-2]["role"] == "user" and sent[-2]["content"][0]["type"] == "tool_result"
        assert sent[-2]["content"][0]["tool_use_id"] == "toolu_2"
    finally:
        await _set_rounds(6)


async def test_final_call_happens_at_max_setting_with_continuation(login):
    ctx = await ctx_for("owner@sipro.co.id", await login("owner@sipro.co.id"))
    await _set_rounds(12)
    try:
        script = [{"content": [{"type": "text", "text": "pot"}], "stop_reason": "max_tokens"}]
        script += [{"content": [_tu(i, "cari_unit")], "stop_reason": "tool_use"} for i in range(1, 13)]
        script += [{"content": [{"type": "text", "text": "akhir"}]}]
        fake = FakeClaude(script)
        set_override(fake)
        _, ev = await _run(ctx)
        assert fake.calls[-1]["tool_choice"] == {"type": "none"}
        assert ev[-1]["type"] == "done" and not any(e["type"] == "error" for e in ev)
    finally:
        await _set_rounds(6)
