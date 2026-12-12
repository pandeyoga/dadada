"""Alat baca Estora AI — setiap alat memetakan ke endpoint GET yang sudah ada (RBAC endpoint tetap berlaku)."""
import re
from urllib.parse import parse_qsl

import kpr_schedule
import reference as ref
from ai import config
from ai.tools import internal_api as api
from ai.tools.registry import Tool, ToolContext, ToolError, register, wrap_untrusted

_DROP = {"org_id", "_id"}


def flat(row: dict, extra: tuple = ()) -> dict:
    """Ambil bidang skalar saja (buang objek bersarang/internal) supaya hasil ringkas."""
    return {k: v for k, v in (row or {}).items()
            if k not in _DROP and (not isinstance(v, (dict, list)) or k in extra)}


def wrap_fields(row: dict, keys: tuple) -> dict:
    """Bungkus teks bebas tulisan pihak luar (catatan, isi komplain, aktivitas) sebagai data tak tepercaya."""
    return {k: (wrap_untrusted(v) if k in keys and isinstance(v, str) and v else v) for k, v in (row or {}).items()}


LEAD_TEXT = ("notes", "note", "description")
ACTIVITY_TEXT = ("body", "note")
COMPLAINT_TEXT = ("subject", "message", "description", "last_message")


async def _get(ctx: ToolContext, path: str, params: dict = None):
    st, data = await api.call(ctx.token, "GET", path, params={k: v for k, v in (params or {}).items() if v not in (None, "")})
    if st >= 400:
        raise ToolError(f"Gagal membaca data ({st}): {api.error_detail(data)}")
    return data


def _lim(inp: dict, default: int = 10, mx: int = 25) -> int:
    return max(1, min(int(inp.get("batas") or default), mx))


def _obj(props: dict, required: list = None) -> dict:
    return {"type": "object", "properties": props, "required": required or [], "additionalProperties": False}


def customer_for(ctx: ToolContext, inp: dict) -> str:
    """Tentukan customer yang boleh dibaca. WA: hanya pembeli terverifikasi milik kontak ini."""
    if ctx.channel == "wa":
        own = (ctx.contact or {}).get("buyer_customer_id")
        if not (ctx.verified and own):
            raise ToolError("Data pribadi hanya untuk nomor yang terverifikasi sebagai pembeli.")
        want = inp.get("customer_id")
        if want and want != own:
            raise ToolError("Saya hanya bisa menampilkan data milik nomor yang terverifikasi ini.")
        return own
    cid = inp.get("customer_id")
    if not cid:
        raise ToolError("customer_id wajib diisi.")
    return cid


# ------------------------------------------------------------------ handlers
async def cari_lead(ctx, inp):
    d = await _get(ctx, "/leads", {"q": inp.get("q"), "stage": inp.get("tahap"), "limit": _lim(inp)})
    rows = [wrap_fields(flat(r), LEAD_TEXT) for r in d.get("data", [])]
    return {"leads": rows, "total": d.get("total"), "counts": d.get("counts"),
            "summary": f"Ditemukan {d.get('total', len(rows))} lead"}


async def detail_lead(ctx, inp):
    d = (await _get(ctx, f"/leads/{inp['lead_id']}")).get("data") or {}
    out = {"lead": wrap_fields(flat(d, extra=("stage_history",)), LEAD_TEXT)}
    try:
        acts = await _get(ctx, "/activities", {"entity_type": "lead", "entity_id": inp["lead_id"], "limit": 10})
        out["aktivitas_terakhir"] = [wrap_fields(flat(a), ACTIVITY_TEXT) for a in acts.get("data", [])]
    except ToolError:
        pass
    return out


# Bidang unit yang aman untuk siapa pun (tanpa lead_name/lead_id/customer_id/deal_id/contract_id pembeli).
UNIT_PUBLIC = ("id", "code", "type", "status", "price", "project_id", "project_name", "block", "cluster_code")
_UNIT_SEARCH = ("code", "type", "block", "cluster_code")


def _public_unit(r: dict) -> dict:
    return {k: r.get(k) for k in UNIT_PUBLIC if k in r}


async def cari_unit(ctx, inp):
    d = await _get(ctx, "/units", {"project_id": inp.get("project_id"), "status": inp.get("status"),
                                    "q": inp.get("q"), "type": inp.get("tipe"), "limit": _lim(inp, 15, 30)})
    if ctx.channel != "wa":
        rows = [flat(r) for r in d.get("data", [])]
        return {"unit": rows, "total": d.get("total"), "summary": f"Ditemukan {d.get('total', len(rows))} unit"}
    # WA: endpoint juga mencari `q` di nama pembeli -> buang baris yang cocok hanya lewat nama itu,
    # dan kembalikan bidang publik saja (identitas pembeli lain tidak pernah sampai ke model).
    q = (inp.get("q") or "").strip().lower()
    raw = [r for r in d.get("data", []) if not q or any(q in str(r.get(k) or "").lower() for k in _UNIT_SEARCH)]
    rows = [_public_unit(r) for r in raw]
    return {"unit": rows, "total": len(rows), "summary": f"Ditemukan {len(rows)} unit"}


async def daftar_harga(ctx, inp):
    d = await _get(ctx, "/units", {"project_id": inp.get("project_id"), "type": inp.get("tipe"),
                                    "status": inp.get("status") or "available", "limit": 30})
    rows = [_public_unit(r) for r in d.get("data", [])]
    out = {"harga_unit": rows, "total": d.get("total")}
    try:
        promos = await _get(ctx, "/pricing/promos", {"active": "true"})
        out["promo_aktif"] = [flat(p) for p in promos.get("data", [])][:10]
    except ToolError:
        pass
    out["summary"] = f"Daftar harga {len(rows)} unit"
    return out


async def simulasi_kpr(ctx, inp):
    plafon, bunga, tenor = int(inp["plafon"]), float(inp["bunga_persen"]), int(inp["tenor_bulan"])
    if plafon <= 0 or tenor <= 0 or bunga < 0:
        raise ToolError("Plafon, bunga, dan tenor harus bernilai positif.")
    cicilan = round(kpr_schedule.annuity(plafon, bunga, tenor))
    out = {"plafon": plafon, "bunga_persen": bunga, "tenor_bulan": tenor, "cicilan_per_bulan": cicilan,
           "catatan": "perkiraan, bukan keputusan bank"}
    if inp.get("penghasilan"):
        ratio = float((await config.get_ai_settings(ctx.org_id))["kpr_max_installment_ratio"])
        batas = round(int(inp["penghasilan"]) * ratio)
        out.update({"penghasilan": int(inp["penghasilan"]), "rasio_maks": ratio, "batas_cicilan": batas,
                    "perkiraan_layak": cicilan <= batas})
    out["summary"] = f"Simulasi KPR: cicilan sekitar Rp{cicilan:,} per bulan (perkiraan, bukan keputusan bank)".replace(",", ".")
    return out


async def skema_bayar(ctx, inp):
    d = await _get(ctx, "/payment-schemes", {"project_id": inp.get("project_id"), "active": "true"})
    rows = d.get("data") if isinstance(d, dict) else d
    return {"skema": [flat(r, extra=("terms", "steps", "installments")) for r in (rows or [])][:15],
            "summary": "Skema pembayaran aktif"}


async def _contracts(ctx, cid):
    d = await _get(ctx, "/contracts", {"customer_id": cid, "limit": 10})
    return d.get("data", [])


async def status_kpr_kontrak(ctx, inp):
    cid = customer_for(ctx, inp)
    out = []
    for c in await _contracts(ctx, cid):
        k = (await _get(ctx, f"/contracts/{c['id']}/kpr")).get("data") or {}
        app = k.get("application") or {}
        out.append({"kontrak": c.get("number"), "unit": c.get("unit_code"), "skema": c.get("scheme"),
                    "kpr_berlaku": k.get("applicable"), "tahap": k.get("stage_label"),
                    "tahap_berikutnya": k.get("next_stage"), "bank": app.get("bank")})
    return {"kontrak": out, "summary": f"Status KPR {len(out)} kontrak"}


async def tagihan_pembeli(ctx, inp):
    cid = customer_for(ctx, inp)
    out = []
    for c in await _contracts(ctx, cid):
        try:
            ar = (await _get(ctx, f"/finance/ar/{c['deal_id']}")).get("data") or {}
        except ToolError:
            continue
        items = [flat(i) for i in ar.get("items", []) if isinstance(i, dict)]
        out.append({"kontrak": c.get("number"), "unit": c.get("unit_code"), "total": ar.get("total"),
                    "sisa_pembeli": ar.get("buyer_outstanding"), "sisa_kpr": ar.get("kpr_outstanding"),
                    "item": items[:24]})
    return {"tagihan": out, "summary": f"Tagihan {len(out)} kontrak"}


async def progres_unit(ctx, inp):
    cid = customer_for(ctx, inp)
    d = await _get(ctx, f"/customers/{cid}/units-construction")
    return {"unit": [flat(b, extra=("unit", "phases", "milestones")) for b in d.get("data", [])][:5],
            "summary": "Progres pembangunan unit"}


async def daftar_komplain(ctx, inp):
    cid = customer_for(ctx, inp) if ctx.channel == "wa" else inp.get("customer_id")
    d = await _get(ctx, "/complaints", {"customer_id": cid, "status": inp.get("status"), "q": inp.get("q"),
                                         "limit": _lim(inp)})
    return {"komplain": [wrap_fields(flat(r), COMPLAINT_TEXT) for r in d.get("data", [])], "total": d.get("total"),
            "summary": f"{d.get('total', 0)} komplain"}


async def riwayat_percakapan_wa(ctx, inp):
    d = (await _get(ctx, f"/leads/{inp['lead_id']}/wa")).get("data") or {}
    msgs = [{"arah": m.get("direction"), "waktu": m.get("created_at"), "isi": m.get("body")}
            for m in (d.get("messages") or [])][-30:]
    text = wrap_untrusted("\n".join(f"[{m['arah']}] {m['isi']}" for m in msgs))
    return {"jendela_24_jam_terbuka": d.get("window_open"), "pesan": text, "jumlah": len(msgs),
            "summary": f"{len(msgs)} pesan WA terakhir"}


async def funnel_penjualan(ctx, inp):
    d = await _get(ctx, "/analytics/sales/funnel", {"period": inp.get("periode"), "group_by": inp.get("kelompok")})
    data = d.get("data", d) if isinstance(d, dict) else {}
    ms = {m.get("code"): m for m in data.get("metrics") or [] if isinstance(m, dict)}
    conv, masuk = ms.get("LED-02") or {}, ms.get("LED-01") or {}
    per_tahap = (conv.get("inputs") or {}).get("per_tahap") or {}
    out = {"periode": data.get("range"),
           "per_tahap": [{"tahap": k, "jumlah": v} for k, v in per_tahap.items()],
           "konversi": [{"dari_ke": s.get("key"), "label": s.get("label"), "dari": s.get("from_count"),
                         "ke": s.get("to_count"), "persen": s.get("value")} for s in conv.get("breakdown") or []],
           "konversi_total_persen": conv.get("value"), "lead_masuk": masuk.get("value"),
           "lead_masuk_per_" + (data.get("group_by") or "source"):
               [{"kunci": b.get("label") or b.get("key"), "jumlah": b.get("value")} for b in masuk.get("breakdown") or []][:15]}
    if conv.get("missing"):
        out["catatan"] = "; ".join(conv["missing"])
    rng = data.get("range") or {}
    out["summary"] = (f"Funnel {rng.get('from')} s/d {rng.get('to')}: " +
                      ", ".join(f"{x['tahap']} {x['jumlah']}" for x in out["per_tahap"]))
    return out


LEAD_TOP_FIELDS = ("id", "name", "stage", "source", "score", "score_band", "assigned_to", "created_at", "updated_at",
                   "interest_unit_type", "notes")


def _lead_row(r: dict) -> dict:
    return wrap_fields({k: r.get(k) for k in LEAD_TOP_FIELDS if r.get(k) is not None}, LEAD_TEXT)


def _check_filter(val, valid: tuple, label: str):
    if not val:
        return None
    parts = [x.strip() for x in str(val).split(",") if x.strip()]
    bad = [x for x in parts if x not in valid]
    if bad:
        raise ToolError(f"{label} tidak dikenal: {', '.join(bad)}. Nilai yang valid: {', '.join(valid)}.")
    return ",".join(parts)


async def lead_teratas(ctx, inp):
    urut, batas = inp.get("urut") or "skor", _lim(inp, 5, 20)
    tahap = _check_filter(inp.get("tahap"), ref.values("lead_stage"), "tahap")
    sumber = _check_filter(inp.get("sumber"), ref.values("lead_source"), "sumber")
    if urut == "nilai":
        # Lead tidak punya kolom nilai; nilai = harga deal (bukan batal), diurutkan di server.
        # Filter tahap/sumber melekat pada lead: tiap lead kandidat dibaca lewat /leads/{id} (RBAC endpoint).
        rows, seen, fetched, truncated = [], set(), 0, False
        deals_params = {"sort": "price", "direction": "desc", "limit": 100, "status": "reserved,booked,completed"}
        d = await _get(ctx, "/deals", deals_params)
        for x in d.get("data", []):
            if x.get("lead_id") in seen or not x.get("price"):
                continue
            seen.add(x.get("lead_id"))
            if tahap or sumber:
                if fetched >= 60:
                    truncated = True
                    break
                fetched += 1
                st, ld = await api.call(ctx.token, "GET", f"/leads/{x.get('lead_id')}")
                ld = ld.get("data") if st < 400 and isinstance(ld, dict) else None
                if not ld or (tahap and ld.get("stage") not in tahap.split(",")) \
                        or (sumber and ld.get("source") not in sumber.split(",")):
                    continue
            rows.append(wrap_fields({k: x.get(k) for k in ("lead_id", "lead_name", "status", "price", "unit_code", "assigned_to")
                                     if x.get(k) is not None}, ("lead_name",) + LEAD_TEXT))
            if len(rows) >= batas:
                break
        filt = "".join([f", tahap={tahap}" if tahap else "", f", sumber={sumber}" if sumber else ""])
        note = "" if len(rows) >= batas else f" (hanya {len(rows)} dari {batas} diminta; dihitung dari 100 deal bernilai tertinggi{filt})"
        if truncated:
            note += "; pencarian dibatasi 60 lead, mungkin ada lead lain yang cocok"
        return {"leads": rows[:batas], "urut": urut,
                "summary": f"{min(len(rows), batas)} lead dengan nilai deal tertinggi{filt} (nilai = harga deal; lead tanpa deal tidak punya nilai){note}"}
    if urut not in ("skor", "terbaru"):
        raise ToolError("urut harus skor, terbaru, atau nilai.")
    d = await _get(ctx, "/leads", {"sort": "score" if urut == "skor" else "created_at", "direction": "desc",
                                    "stage": tahap, "source": sumber, "limit": batas})
    rows = [_lead_row(r) for r in d.get("data", [])]
    return {"leads": rows, "urut": urut, "total": d.get("total"),
            "summary": f"{len(rows)} lead teratas menurut {urut} dari {d.get('total', len(rows))}"}


async def ringkasan_stok(ctx, inp):
    per_status, per_tipe, total, skip, truncated = {}, {}, 0, 0, False
    for _ in range(25):
        d = await _get(ctx, "/units", {"project_id": inp.get("proyek_id"), "limit": 200, "skip": skip})
        rows = d.get("data", [])
        for u in rows:
            st, tp = u.get("status") or "-", u.get("type") or "-"
            per_status[st] = per_status.get(st, 0) + 1
            per_tipe.setdefault(tp, {})
            per_tipe[tp][st] = per_tipe[tp].get(st, 0) + 1
        total += len(rows)
        skip += len(rows)
        if not rows or skip >= (d.get("total") or 0):
            break
    else:
        truncated = True
    out = {"total": total, "per_status": per_status, "per_tipe": per_tipe,
           "summary": f"{total} unit: " + ", ".join(f"{k} {v}" for k, v in per_status.items())}
    if truncated:
        out["catatan"] = "Hasil dipotong; hanya sebagian unit yang dihitung."
    return out


# ------------------------------------------------------------------ katalog endpoint (api_get)
# Hanya GET bisnis yang hanya-baca. Di luar daftar ini (ai, channels, inbox, wa, settings, users/admin, auth,
# webhooks, ekspor, berkas) tidak pernah masuk katalog: ada yang berefek samping atau memuat rahasia.
_ALLOW = re.compile(r"^/api/(leads|deals|units|projects|masterplan|site-plan|pricing|payment-schemes|allin-schemes|kpr|"
                    r"kpr-products|financing|corp-financing|complaints|appointments|surveys|construction|build|handover|"
                    r"contracts|customers|activities|analytics|aging|drilldown|targets)(/|$)", re.I)
_DENY = re.compile(r"^/api/(admin|auth|webhooks|portal|public|ai|channels|inbox|wa|settings|users)(/|$)"
                   r"|\.(xlsx|csv|pdf|zip)$|/(export|exports|download|pdf)(/|$)|/files/|/wa(/|$)", re.I)
_catalog_cache: list = []


def endpoint_catalog() -> list:
    if _catalog_cache:
        return _catalog_cache
    import server
    for path, ops in server.app.openapi().get("paths", {}).items():
        g = ops.get("get")
        if not g or not _ALLOW.match(path) or _DENY.search(path):
            continue
        params = [p["name"] for p in g.get("parameters", []) if p.get("in") == "query"]
        _catalog_cache.append({"path": path, "ringkasan": g.get("summary") or "", "query": params,
                               "rx": re.compile("^" + re.sub(r"\{[^}/]+\}", "[^/]+", re.escape(path).replace(r"\{", "{").replace(r"\}", "}")) + "$")})
    return _catalog_cache


async def cari_endpoint(ctx, inp):
    words = [w for w in re.split(r"\W+", inp["kata_kunci"].lower()) if w]
    scored = []
    for e in endpoint_catalog():
        hay = (e["path"] + " " + e["ringkasan"]).lower()
        s = sum(w in hay for w in words)
        if s:
            scored.append((s, e))
    scored.sort(key=lambda x: -x[0])
    return {"endpoint": [{k: e[k] for k in ("path", "ringkasan", "query")} for _, e in scored[:15]],
            "summary": f"{min(len(scored), 15)} endpoint cocok"}


async def api_get(ctx, inp):
    path = inp["path"].split("?")[0]
    if ".." in path or not any(e["rx"].match(path) for e in endpoint_catalog()):
        raise ToolError("Path tidak ada di katalog endpoint yang diizinkan. Gunakan cari_endpoint dulu.")
    params = dict(parse_qsl(inp.get("query") or ""))
    return {"hasil": await _get(ctx, path, params), "summary": f"Membaca {path}"}


# ------------------------------------------------------------------ registrasi
S = {"type": "string"}
I = {"type": "integer"}


def register_all():
    R = register
    R(Tool("cari_lead", "Cari lead berdasarkan nama/telepon/email dan/atau tahap. Hanya lead yang boleh dilihat pengguna.",
           _obj({"q": S, "tahap": S, "batas": I}), "read", "staff", cari_lead, "Mencari lead"))
    R(Tool("detail_lead", "Detail satu lead beserta aktivitas terakhir.", _obj({"lead_id": S}, ["lead_id"]),
           "read", "staff", detail_lead, "Membaca lead"))
    R(Tool("cari_unit", "Cari unit/stok rumah menurut proyek, status, tipe, atau kode.",
           _obj({"project_id": S, "status": S, "q": S, "tipe": S, "batas": I}), "read", "any", cari_unit, "Memeriksa stok unit"))
    R(Tool("daftar_harga", "Daftar harga unit tersedia dan promo aktif.",
           _obj({"project_id": S, "tipe": S, "status": S}), "read", "any", daftar_harga, "Membaca daftar harga"))
    R(Tool("simulasi_kpr", "Simulasi cicilan KPR (anuitas). Jika penghasilan diberikan, bandingkan dengan batas rasio cicilan. "
           "Selalu sebut hasilnya perkiraan, bukan keputusan bank.",
           _obj({"plafon": I, "bunga_persen": {"type": "number"}, "tenor_bulan": I, "penghasilan": I},
                ["plafon", "bunga_persen", "tenor_bulan"]), "read", "any", simulasi_kpr, "Menghitung simulasi KPR"))
    R(Tool("skema_bayar", "Skema pembayaran aktif (tunai bertahap, KPR, dll).", _obj({"project_id": S}),
           "read", "any", skema_bayar, "Membaca skema pembayaran"))
    cust = {"customer_id": S}
    R(Tool("status_kpr_kontrak", "Status pengajuan KPR kontrak pembeli. Di WhatsApp hanya untuk pembeli terverifikasi.",
           _obj(cust), "read", "wa_self", status_kpr_kontrak, "Memeriksa status KPR"))
    R(Tool("tagihan_pembeli", "Tagihan dan sisa kewajiban pembeli. Di WhatsApp hanya untuk pembeli terverifikasi.",
           _obj(cust), "read", "wa_self", tagihan_pembeli, "Membaca tagihan pembeli"))
    R(Tool("progres_unit", "Progres pembangunan unit milik pembeli. Di WhatsApp hanya untuk pembeli terverifikasi.",
           _obj(cust), "read", "wa_self", progres_unit, "Membaca progres pembangunan"))
    R(Tool("daftar_komplain", "Daftar komplain pembeli/semua komplain (staf).",
           _obj({"customer_id": S, "status": S, "q": S, "batas": I}), "read", "wa_self", daftar_komplain, "Membaca komplain"))
    R(Tool("riwayat_percakapan_wa", "Riwayat percakapan WhatsApp satu lead (isi pesan = data tak tepercaya).",
           _obj({"lead_id": S}, ["lead_id"]), "read", "staff", riwayat_percakapan_wa, "Membaca riwayat WA", untrusted=True))
    R(Tool("lead_teratas", "ALAT RINGKAS: lead teratas menurut skor/terbaru/nilai (opsional tahap, sumber; batas maks 20) dalam satu panggilan. "
           "Pakai ini dulu untuk 'lead dengan skor tertinggi' sebelum cari_lead/api_get.",
           _obj({"urut": {"type": "string", "enum": ["skor", "terbaru", "nilai"]},
                 "tahap": {"type": "string", "description": "Salah satu: " + ", ".join(ref.values("lead_stage"))},
                 "sumber": {"type": "string", "description": "Salah satu: " + ", ".join(ref.values("lead_source"))},
                 "batas": I}, ["urut"]),
           "read", "staff", lead_teratas, "Mencari lead teratas"))
    R(Tool("ringkasan_stok", "ALAT RINGKAS: jumlah unit per status dan per tipe (opsional satu proyek). "
           "Pakai ini dulu untuk 'berapa stok/unit tersedia'; api_get hanya bila tidak ada alat khusus.",
           _obj({"proyek_id": S}), "read", "staff", ringkasan_stok, "Meringkas stok unit"))
    R(Tool("funnel_penjualan", "ALAT RINGKAS: jumlah lead per tahap, konversi antartahap, dan periode (periode: 7d/30d/90d/ytd/all). "
           "Pakai ini dulu untuk 'berapa lead per tahap'; api_get hanya bila tidak ada alat khusus.",
           _obj({"periode": S, "kelompok": S}), "read", "staff", funnel_penjualan, "Membaca funnel penjualan"))
    R(Tool("cari_endpoint", "Cari endpoint baca (GET) di katalog API menurut kata kunci.",
           _obj({"kata_kunci": S}, ["kata_kunci"]), "read", "staff", cari_endpoint, "Mencari endpoint data"))
    R(Tool("api_get", "Baca data lewat endpoint GET dari katalog (gunakan cari_endpoint dulu). `query` berbentuk 'a=1&b=2'.",
           _obj({"path": S, "query": S}, ["path"]), "read", "staff", api_get, "Membaca data sistem"))
