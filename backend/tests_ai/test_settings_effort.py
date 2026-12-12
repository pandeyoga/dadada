"""PUT /api/ai/settings: effort_copilot & copilot_max_tool_rounds (dipakai halaman Pengaturan AI)."""


async def test_put_settings_roundtrip_effort_and_rounds(client, login, auth):
    h = auth(await login("owner@sipro.co.id"))
    r = await client.put("/api/ai/settings", headers=h, json={"effort_copilot": "high", "copilot_max_tool_rounds": 9})
    assert r.status_code == 200, r.text
    d = (await client.get("/api/ai/settings", headers=h)).json()["data"]
    assert d["effort_copilot"] == "high" and d["copilot_max_tool_rounds"] == 9
    r = await client.put("/api/ai/settings", headers=h, json={"effort_copilot": "medium", "copilot_max_tool_rounds": 6})
    assert r.status_code == 200


async def test_put_settings_rejects_invalid_effort_and_rounds(client, login, auth):
    h = auth(await login("owner@sipro.co.id"))
    assert (await client.put("/api/ai/settings", headers=h, json={"effort_copilot": "ultra"})).status_code == 400
    assert (await client.put("/api/ai/settings", headers=h, json={"copilot_max_tool_rounds": 13})).status_code == 400
    assert (await client.put("/api/ai/settings", headers=h, json={"copilot_max_tool_rounds": 1})).status_code == 400
