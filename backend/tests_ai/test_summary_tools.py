"""Alat ringkas Copilot: lead_teratas, funnel_penjualan (diperkaya), ringkasan_stok."""
from ai.tools import catalog, registry  # noqa: F401
from db import db, ORG_ID
from tests_ai.helpers import ctx_for, make_lead


async def _set_score(lead_id, score):
    await db.leads.update_one({"id": lead_id}, {"$set": {"score": score}})


async def test_lead_teratas_sales_view_own_sorted_by_score(client, login, auth):
    t1, t2 = await login("sales@sipro.co.id"), await login("sales2@sipro.co.id")
    a = await make_lead(client, auth, t1, "Skor Rendah")
    b = await make_lead(client, auth, t1, "Skor Tinggi")
    c = await make_lead(client, auth, t1, "Skor Tengah")
    other = await make_lead(client, auth, t2, "Milik Orang Lain")
    for lead, sc in ((a, 10), (b, 97), (c, 50), (other, 100)):
        await _set_score(lead["id"], sc)
    ctx = await ctx_for("sales@sipro.co.id", t1)
    r = await registry.run(ctx, "lead_teratas", {"urut": "skor", "batas": 20})
    assert r["ok"], r
    rows = r["data"]["leads"]
    ids = [x["id"] for x in rows]
    assert other["id"] not in ids
    assert ids.index(b["id"]) < ids.index(c["id"]) < ids.index(a["id"])
    scores = [x.get("score") or 0 for x in rows]
    assert scores == sorted(scores, reverse=True)
    assert r.get("summary") or r["data"].get("summary")


async def test_lead_teratas_batas_capped_and_filters(client, login, auth):
    t = await login("owner@sipro.co.id")
    for i in range(3):
        await make_lead(client, auth, t, f"Banyak {i}")
    ctx = await ctx_for("owner@sipro.co.id", t)
    r = await registry.run(ctx, "lead_teratas", {"urut": "terbaru", "batas": 2})
    assert r["ok"] and len(r["data"]["leads"]) == 2
    r = await registry.run(ctx, "lead_teratas", {"urut": "skor", "batas": 500})
    assert r["ok"] and len(r["data"]["leads"]) <= 20
    r = await registry.run(ctx, "lead_teratas", {"urut": "skor", "tahap": "acquisition", "sumber": "manual", "batas": 5})
    assert r["ok"] and all(x["stage"] == "acquisition" and x["source"] == "manual" for x in r["data"]["leads"])
    assert r["data"]["leads"], "seharusnya ada lead manual di tahap acquisition"


async def test_lead_teratas_terbaru_order(client, login, auth):
    t = await login("owner@sipro.co.id")
    await make_lead(client, auth, t, "Terbaru Paling Baru")
    ctx = await ctx_for("owner@sipro.co.id", t)
    r = await registry.run(ctx, "lead_teratas", {"urut": "terbaru", "batas": 5})
    stamps = [x["created_at"] for x in r["data"]["leads"]]
    assert stamps == sorted(stamps, reverse=True)


async def test_funnel_penjualan_matches_endpoint(client, login, auth):
    t = await login("owner@sipro.co.id")
    ctx = await ctx_for("owner@sipro.co.id", t)
    r = await registry.run(ctx, "funnel_penjualan", {"periode": "all"})
    assert r["ok"], r
    d = r["data"]
    ep = (await client.get("/api/analytics/sales/funnel", headers=auth(t), params={"period": "all"})).json()["data"]
    led02 = next(m for m in ep["metrics"] if m["code"] == "LED-02")
    per_tahap = led02["inputs"]["per_tahap"]
    assert {x["tahap"]: x["jumlah"] for x in d["per_tahap"]} == per_tahap
    assert len(d["konversi"]) == len(led02["breakdown"])
    for mine, theirs in zip(d["konversi"], led02["breakdown"]):
        assert mine["dari_ke"] == theirs["key"] and mine["persen"] == theirs["value"]
        assert mine["dari"] == theirs["from_count"] and mine["ke"] == theirs["to_count"]
    assert d["konversi_total_persen"] == led02["value"]
    assert d["periode"]["from"] == ep["range"]["from"] and d["periode"]["to"] == ep["range"]["to"]


async def test_ringkasan_stok_matches_units(client, login, auth):
    t = await login("owner@sipro.co.id")
    ctx = await ctx_for("owner@sipro.co.id", t)
    proj = await db.projects.find_one({"org_id": ORG_ID, "id": {"$in": await db.units.distinct("project_id", {"org_id": ORG_ID})}}, {"_id": 0})
    assert proj, "seed harus punya proyek berunit"
    units = await db.units.find({"org_id": ORG_ID, "project_id": proj["id"]}, {"_id": 0}).to_list(5000)
    r = await registry.run(ctx, "ringkasan_stok", {"proyek_id": proj["id"]})
    assert r["ok"], r
    d = r["data"]
    exp_status, exp_type = {}, {}
    for u in units:
        exp_status[u["status"]] = exp_status.get(u["status"], 0) + 1
        k = u.get("type") or "-"
        exp_type.setdefault(k, {})
        exp_type[k][u["status"]] = exp_type[k].get(u["status"], 0) + 1
    assert d["total"] == len(units)
    assert {k: v for k, v in d["per_status"].items() if v} == exp_status
    assert {k: {s: n for s, n in v.items() if n} for k, v in d["per_tipe"].items()} == exp_type
    # tanpa proyek_id: seluruh organisasi
    r2 = await registry.run(ctx, "ringkasan_stok", {})
    assert r2["ok"] and r2["data"]["total"] == await db.units.count_documents({"org_id": ORG_ID})


async def test_summary_tools_are_read_nonstrict():
    for n in ("lead_teratas", "ringkasan_stok", "funnel_penjualan"):
        assert not registry.get(n).kind in registry.STRICT_KINDS
    assert "api_get" in registry.get("lead_teratas").description


async def _deal(lead, price, status, email, name=None):
    from core_utils import new_id
    did = new_id()
    await db.deals.insert_one({"id": did, "org_id": ORG_ID, "lead_id": lead["id"], "unit_id": None, "price": price,
                               "status": status, "assigned_to": email, "created_at": "2099-01-01T00:00:00+00:00"})
    return did


async def test_lead_teratas_nilai_order_cancelled_dedupe_wrapped(client, login, auth):
    t = await login("owner@sipro.co.id")
    cancelled = await make_lead(client, auth, t, "Batal Mahal")
    dup = await make_lead(client, auth, t, "Dua Deal")
    low = await make_lead(client, auth, t, "Deal Murah")
    await _deal(cancelled, 9_900_000_000_000, "cancelled", "owner@sipro.co.id")
    await _deal(dup, 8_800_000_000_000, "booked", "owner@sipro.co.id")
    await _deal(dup, 7_700_000_000_000, "reserved", "owner@sipro.co.id")
    await _deal(low, 6_600_000_000_000, "reserved", "owner@sipro.co.id")
    ctx = await ctx_for("owner@sipro.co.id", t)
    r = await registry.run(ctx, "lead_teratas", {"urut": "nilai", "batas": 20})
    assert r["ok"], r
    rows = r["data"]["leads"]
    ids = [x["lead_id"] for x in rows]
    assert cancelled["id"] not in ids and ids.count(dup["id"]) == 1
    assert ids.index(dup["id"]) < ids.index(low["id"])
    prices = [x["price"] for x in rows]
    assert prices == sorted(prices, reverse=True)
    assert next(x for x in rows if x["lead_id"] == dup["id"])["price"] == 8_800_000_000_000
    assert all(x["lead_name"].startswith("<data_tak_tepercaya") for x in rows)


async def test_lead_teratas_nilai_sales_view_own(client, login, auth):
    t1, t2 = await login("sales@sipro.co.id"), await login("sales2@sipro.co.id")
    mine = await make_lead(client, auth, t1, "Deal Saya")
    other = await make_lead(client, auth, t2, "Deal Orang Lain")
    await _deal(mine, 1_100_000_000, "booked", "sales@sipro.co.id")
    await _deal(other, 5_500_000_000_000, "booked", "sales2@sipro.co.id")
    ctx = await ctx_for("sales@sipro.co.id", t1)
    r = await registry.run(ctx, "lead_teratas", {"urut": "nilai", "batas": 20})
    assert r["ok"], r
    ids = [x["lead_id"] for x in r["data"]["leads"]]
    assert mine["id"] in ids and other["id"] not in ids
    deals = await db.deals.find({"lead_id": {"$in": ids}}, {"_id": 0, "assigned_to": 1}).to_list(100)
    assert deals and all(d.get("assigned_to") == "sales@sipro.co.id" for d in deals)


async def test_lead_teratas_nilai_applies_sumber_and_tahap(client, login, auth):
    t = await login("owner@sipro.co.id")
    ig = await make_lead(client, auth, t, "Nilai Meta")
    wa = await make_lead(client, auth, t, "Nilai WA")
    await db.leads.update_one({"id": ig["id"]}, {"$set": {"source": "meta_ads", "stage": "nurturing"}})
    await db.leads.update_one({"id": wa["id"]}, {"$set": {"source": "whatsapp", "stage": "acquisition"}})
    await _deal(ig, 9_100_000_000_000, "booked", "owner@sipro.co.id")
    await _deal(wa, 9_200_000_000_000, "booked", "owner@sipro.co.id")
    ctx = await ctx_for("owner@sipro.co.id", t)
    r = await registry.run(ctx, "lead_teratas", {"urut": "nilai", "sumber": "meta_ads", "batas": 20})
    assert r["ok"], r
    ids = [x["lead_id"] for x in r["data"]["leads"]]
    assert ig["id"] in ids and wa["id"] not in ids and "sumber=meta_ads" in r["summary"]
    r = await registry.run(ctx, "lead_teratas", {"urut": "nilai", "tahap": "acquisition", "batas": 20})
    ids = [x["lead_id"] for x in r["data"]["leads"]]
    assert wa["id"] in ids and ig["id"] not in ids


async def test_lead_teratas_rejects_invalid_filter_values(client, login):
    ctx = await ctx_for("owner@sipro.co.id", await login("owner@sipro.co.id"))
    for inp in ({"urut": "nilai", "sumber": "instagram"}, {"urut": "skor", "tahap": "baru"}):
        r = await registry.run(ctx, "lead_teratas", inp)
        assert not r["ok"] and "Nilai yang valid" in str(r)
