"""Penjaga anggaran proyek (Tahap 2c): aturan DETERMINISTIK atas item anggaran -> `ai_budget_alerts`.

Angka dihitung kode lewat `budget_engine` (sumber yang sama dengan halaman anggaran); Claude hanya
menulis penjelasan + saran dari angka itu (tanpa alat, effort `low`). Tidak pernah menulis ke
`budget_items`/realisasi. Koleksi `ai_budget_alerts` berbagi nama dengan penanda peringatan biaya AI
bulanan (`ai/budget.py`, dokumen tanpa `rule`); semua kueri di sini memakai `rule` yang ada."""
import json
import logging
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import budget_engine as be
import settings_store as ss
from ai import budget, config
from ai.tools import registry
from core_utils import new_id, now_iso
from db import db, ORG_ID

logger = logging.getLogger("estora.ai.budget_guard")
WIB = ZoneInfo("Asia/Jakarta")
RULES = ("over_rab", "near_exhausted", "spike", "category_over")
SEVERITY = {"over_rab": "tinggi", "category_over": "tinggi", "near_exhausted": "sedang", "spike": "sedang"}
RULE_LABEL = {"over_rab": "Lewat RAB", "near_exhausted": "Hampir habis, fisik tertinggal",
              "spike": "Lonjakan realisasi", "category_over": "Kategori lewat RAB"}
LIVE_STATUS = ("open", "ack")  # dedup: peringatan yang belum ditutup (ack = sudah dilihat, bukan selesai)
SPIKE_WEEKS = 8
SYSTEM = ("Anda membantu tim keuangan proyek properti. Untuk setiap peringatan anggaran pada data, tulis "
          "'penjelasan' (1 kalimat) dan 'saran' (1 kalimat tindakan) dalam Bahasa Indonesia. Gunakan HANYA angka "
          "yang ada pada data; jangan menambah, menghitung ulang, atau mengarang angka. Tanpa emoji.")
OUT_SCHEMA = {"type": "json_schema", "schema": {
    "type": "object", "additionalProperties": False, "required": ["alerts"],
    "properties": {"alerts": {"type": "array", "items": {
        "type": "object", "additionalProperties": False, "required": ["id", "penjelasan", "saran"],
        "properties": {"id": {"type": "string"}, "penjelasan": {"type": "string"}, "saran": {"type": "string"}}}}}}}


def rp(n) -> str:
    return "Rp" + f"{int(round(n or 0)):,}".replace(",", ".")


async def thresholds(org_id: str) -> dict:
    return {"near": float(await ss.get("ai.budget_near_pct", org_id=org_id)),
            "lag": float(await ss.get("ai.budget_progress_lag_pct", org_id=org_id)),
            "spike": float(await ss.get("ai.budget_spike_factor", org_id=org_id))}


def _wib_date(iso: str):
    try:
        d = datetime.fromisoformat(str(iso))
    except (TypeError, ValueError):
        return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=ZoneInfo("UTC"))
    return d.astimezone(WIB).date()


def weekly_figures(docs: list, today) -> tuple:
    """(realisasi 7 hari terakhir, rata-rata mingguan 8 minggu sebelumnya) dari dokumen realisasi ber-tanggal."""
    last_from = today - timedelta(days=6)
    prior_from = last_from - timedelta(weeks=SPIKE_WEEKS)
    last7 = prior = 0
    for d in docs:
        if d.get("kind") != "realisasi":
            continue
        day = _wib_date(d.get("date"))
        if day is None:
            continue
        if last_from <= day <= today:
            last7 += d["amount"]
        elif prior_from <= day < last_from:
            prior += d["amount"]
    return last7, prior / SPIKE_WEEKS


def _template(rule: str, name: str, n: dict) -> tuple:
    """Penjelasan + saran bawaan (deterministik); dipakai bila Claude gagal / mode simulasi."""
    if rule == "over_rab":
        return (f"Realisasi {name} {rp(n['realisasi'])} melewati RAB {rp(n['rab'])} ({n['pct']}%).",
                "Tinjau penyebabnya dan ajukan revisi anggaran beralasan atau change order.")
    if rule == "near_exhausted":
        return (f"Realisasi {name} sudah {n['pct']}% dari RAB, padahal progres fisik baru {n['progress_pct']}%.",
                "Periksa apakah ada pembayaran di muka atau pemborosan sebelum biaya berikutnya disetujui.")
    if rule == "spike":
        return (f"Realisasi {name} 7 hari terakhir {rp(n['last7'])}, jauh di atas rata-rata mingguan {rp(n['weekly_avg'])}.",
                "Verifikasi dokumen biaya minggu ini dan pastikan tidak ada pencatatan ganda.")
    return (f"Total kategori {name} {rp(n['realisasi'])} melewati RAB kategori {rp(n['rab'])} ({n['pct']}%).",
            "Tinjau item di kategori ini dan putuskan penambahan anggaran atau pemangkasan biaya.")


def find_violations(project: dict, th: dict, today, progress: float) -> list:
    """Daftar pelanggaran mentah {key, rule, item_id, item_name, category, numbers} untuk satu proyek."""
    out = []
    for it in project["items"]:
        if it.get("active") is False:
            continue
        planned = be._i(it.get("planned"))
        if planned <= 0:
            continue
        real = be._i(it["realized"])
        pct = round(real / planned * 100, 1)
        base = {"item_id": it["id"], "item_name": it.get("name") or it.get("code"), "category": it["category"]}
        nums = {"rab": planned, "realisasi": real, "pct": pct}
        if real > planned:
            out.append({**base, "rule": "over_rab", "numbers": nums})
        elif real >= th["near"] * planned and progress < th["lag"] * 100:
            out.append({**base, "rule": "near_exhausted", "numbers": {**nums, "progress_pct": round(progress, 1)}})
        last7, avg = weekly_figures(it["documents"], today)
        if avg > 0 and last7 > th["spike"] * avg:
            out.append({**base, "rule": "spike", "numbers": {**nums, "last7": round(last7), "weekly_avg": round(avg)}})
    for c in project["categories"]:
        planned = be._i(c["planned"])
        if planned > 0 and be._i(c["realized"]) > planned:
            real = be._i(c["realized"])
            out.append({"item_id": None, "item_name": None, "category": c["category"], "rule": "category_over",
                        "numbers": {"rab": planned, "realisasi": real, "pct": round(real / planned * 100, 1)}})
    return out


async def _narrate(org_id: str, alerts: list) -> dict:
    """{alert_id: (penjelasan, saran)} dari Claude; kosong bila gagal (pemanggil memakai templat)."""
    from ai.client import get_claude
    payload = {"alerts": [{"id": a["id"], "aturan": RULE_LABEL[a["rule"]], "item": a.get("item_name") or a["category"],
                           "angka": a["numbers"], "penjelasan_dasar": a["explanation"], "saran_dasar": a["suggestion"]}
                          for a in alerts]}
    try:
        s = await config.get_ai_settings(org_id)
        res = await (await get_claude(org_id)).turn(
            model=s["model_main"], system=[{"type": "text", "text": SYSTEM}], tools=[], effort="low", max_tokens=1500,
            messages=[{"role": "user", "content": [{"type": "text", "text": json.dumps(payload, ensure_ascii=False)}]}],
            on_text=None, context={"purpose": "budget_guard", "org_id": org_id}, output_format=OUT_SCHEMA)
        text = "".join(b.get("text", "") for b in res["content"] if b.get("type") == "text")
        rows = json.loads(text)["alerts"]
        return {r["id"]: (str(r["penjelasan"]).strip(), str(r["saran"]).strip()) for r in rows
                if r.get("penjelasan") and r.get("saran")}
    except Exception:  # noqa: BLE001  (narasi opsional: templat deterministik tetap berlaku)
        logger.warning("Narasi penjaga anggaran gagal; memakai templat", exc_info=True)
        return {}


async def _recipients(org_id: str, project_id: str) -> list:
    proj = await db.projects.find_one({"id": project_id, "org_id": org_id}, {"_id": 0, "members": 1}) or {}
    emails = set()
    if proj.get("members"):
        async for u in db.users.find({"org_id": org_id, "email": {"$in": proj["members"]}, "role": "project_manager",
                                      "is_active": {"$ne": False}}, {"_id": 0, "email": 1}):
            emails.add(u["email"])
    async for u in db.users.find({"org_id": org_id, "role": "finance_manager", "is_active": {"$ne": False}},
                                 {"_id": 0, "email": 1}):
        emails.add(u["email"])
    return sorted(emails)


async def scan_project(org_id: str, project_id: str) -> list:
    """Jalankan keempat aturan untuk satu proyek; simpan pelanggaran BARU (dedup per proyek+item/kategori+aturan
    selama belum ditutup), beri narasi, kirim satu notifikasi ringkas per penerima. Mengembalikan alert baru."""
    th = await thresholds(org_id)
    alert_pct = float(await ss.get("budget.alert_pct", org_id=org_id, project_id=project_id) or 90)
    project = await be.compute_project(org_id, project_id, alert_pct=alert_pct)
    if not project["items"]:
        return []
    proj_doc = await db.projects.find_one({"id": project_id, "org_id": org_id}, {"_id": 0, "construction_progress": 1}) or {}
    progress = float(proj_doc.get("construction_progress") or 0)
    today = datetime.now(WIB).date()
    found = find_violations(project, th, today, progress)
    live = {(a.get("item_id") or f"cat:{a['category']}", a["rule"]) async for a in db.ai_budget_alerts.find(
        {"org_id": org_id, "project_id": project_id, "rule": {"$exists": True}, "status": {"$in": list(LIVE_STATUS)}},
        {"_id": 0, "item_id": 1, "category": 1, "rule": 1})}
    new = []
    for v in found:
        if (v["item_id"] or f"cat:{v['category']}", v["rule"]) in live:
            continue
        expl, sug = _template(v["rule"], v["item_name"] or v["category"], v["numbers"])
        new.append({"id": new_id(), "org_id": org_id, "project_id": project_id, "project_name": project.get("project_name"),
                    **v, "severity": SEVERITY[v["rule"]], "explanation": expl, "suggestion": sug,
                    "status": "open", "created_at": now_iso()})
    if not new:
        return []
    for aid, (expl, sug) in (await _narrate(org_id, new)).items():
        for a in new:
            if a["id"] == aid:
                a["explanation"], a["suggestion"] = expl, sug
    await db.ai_budget_alerts.insert_many([dict(a) for a in new])
    from engine import create_notification
    body = "; ".join(f"{RULE_LABEL[a['rule']]}: {a.get('item_name') or a['category']}" for a in new)[:300]
    for email in await _recipients(org_id, project_id):
        await create_notification(user_email=email, type="budget", related_entity_type="budget_item",
                                  related_entity_id=project_id, org_id=org_id,
                                  title=f"{len(new)} peringatan anggaran baru: {project.get('project_name')}", body=body)
    return new


async def _orgs() -> list:
    return await db.orgs.distinct("id") or [ORG_ID]


async def ai_ready(org_id: str, flag: str) -> bool:
    """Job AI hanya jalan bila fitur menyala, AI tidak `off`, dan anggaran AI bulanan belum habis."""
    if not await ss.get(f"ai.{flag}", org_id=org_id):
        return False
    if (await config.get_ai_settings(org_id))["effective_mode"] == "off":
        return False
    return (await budget.budget_state(org_id))["state"] != "stop"


async def daily_tick() -> int:
    total = 0
    try:
        for org in await _orgs():
            try:
                if not await ai_ready(org, "budget_guard_enabled"):
                    continue
                for pid in await db.budget_items.distinct("project_id", {"org_id": org}):
                    try:
                        total += len(await scan_project(org, pid))
                    except Exception:  # noqa: BLE001
                        logger.exception("Penjaga anggaran gagal untuk proyek %s", pid)
            except Exception:  # noqa: BLE001
                logger.exception("Penjaga anggaran gagal untuk org %s", org)
    except Exception:  # noqa: BLE001
        logger.exception("Penjaga anggaran harian gagal")
    return total


# ---------------------------------------------------------------- alat Copilot `peringatan_anggaran`
async def _tool(ctx, inp: dict) -> dict:
    from ai.tools.read_tools import _get
    d = await _get(ctx, "/ai/budget-alerts", {"project_id": inp.get("project_id"), "status": inp.get("status") or "open"})
    rows = [{k: a[k] for k in ("project_name", "item_name", "category", "rule", "severity", "numbers", "explanation",
                                "suggestion", "status", "created_at")} for a in d.get("data", [])][:25]
    return {"peringatan": rows, "summary": f"{len(rows)} peringatan anggaran"}


def register_tools() -> None:
    registry.register(registry.Tool(
        "peringatan_anggaran",
        "Daftar peringatan anggaran proyek dari penjaga anggaran AI (lewat RAB, hampir habis tapi fisik tertinggal, "
        "lonjakan, kategori lewat RAB). Hanya membaca.",
        {"type": "object", "properties": {"project_id": {"type": "string"},
                                          "status": {"type": "string", "enum": ["open", "ack", "resolved"]}},
         "required": [], "additionalProperties": False},
        "read", "staff", _tool, "Membaca peringatan anggaran"))
