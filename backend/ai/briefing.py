"""Briefing pagi & laporan mingguan (Tahap 2b).

Angka dikumpulkan KODE lewat endpoint GET yang ada, dipanggil in-process dengan TOKEN PENERIMA (RBAC tetap
berlaku; bagian yang 403 dihilangkan). Claude hanya menulis narasi dari angka itu (tanpa alat, effort `low`,
dilarang menambah angka). Hasil = percakapan Copilot milik penerima + notifikasi bertaut `/ai?c=<id>`;
fakta disimpan apa adanya di pesan pertama supaya bisa diaudit."""
import json
import logging
from datetime import datetime, timedelta, timezone

from ai import budget, budget_guard, config, conversations
from ai.budget_guard import WIB, rp
from ai.tools import internal_api as api
from core_utils import now_iso
from db import db, ORG_ID

logger = logging.getLogger("estora.ai.briefing")
KINDS = ("pagi", "mingguan")
TITLE = {"pagi": "Briefing pagi", "mingguan": "Laporan mingguan"}
MAX_PROJECTS = 8
MAX_TOKENS = 4000  # dibagi dengan adaptive thinking; narasi sendiri pendek
SYSTEM = ("Anda menulis {judul} untuk staf perusahaan properti. Tulis 3 sampai 6 poin singkat dalam Bahasa "
          "Indonesia dari data JSON yang diberikan; sebut hal yang perlu perhatian lebih dulu. Gunakan HANYA angka "
          "yang ada pada data: jangan menambah, menghitung ulang, membulatkan, atau mengarang angka. Bagian yang "
          "tidak ada pada data berarti tidak boleh Anda ulas. Tanpa emoji.")


def window(kind: str, now: datetime = None) -> tuple:
    """(awal, akhir, label) rentang data dalam UTC ISO; pagi = kemarin (WIB), mingguan = 7 hari penuh sebelum hari ini."""
    today = (now or datetime.now(WIB)).astimezone(WIB).replace(hour=0, minute=0, second=0, microsecond=0)
    start = today - timedelta(days=1 if kind == "pagi" else 7)
    end = today - timedelta(microseconds=1)
    label = start.strftime("%d-%m-%Y") if kind == "pagi" else f"{start:%d-%m-%Y} s.d. {end:%d-%m-%Y}"
    return start.astimezone(timezone.utc).isoformat(), end.astimezone(timezone.utc).isoformat(), label


async def _get(token: str, path: str, params: dict = None):
    """Data endpoint GET atau None (403 = bagian dihilangkan; galat lain dicatat lalu dihilangkan juga)."""
    st, data = await api.call(token, "GET", path, params={k: v for k, v in (params or {}).items() if v not in (None, "")})
    if st == 200 and isinstance(data, dict):
        return data
    if st != 403:
        logger.warning("Briefing: GET %s -> %s", path, st)
    return None


async def collect_facts(user: dict, *, kind: str = "pagi") -> dict:
    """Bagian: penjualan, penagihan, komplain, proyek, anggaran (yang 403 untuk penerima tidak ada)."""
    from security import create_access_token
    org = user.get("org_id", ORG_ID)
    token = create_access_token(user["id"], user["email"], user["role"], org)
    start, end, label = window(kind)
    facts = {"jenis": kind, "periode": label}

    d = await _get(token, "/leads", {"created_from": start, "created_to": end, "limit": 1})
    if d is not None:
        c = d.get("counts") or {}
        facts["penjualan"] = {"lead_baru": d.get("total", 0), "lead_tahap_booking_saat_ini": c.get("booking", 0),
                              "lead_tahap_appointment_saat_ini": c.get("appointment", 0)}
    d = await _get(token, "/finance/ar/aging")
    if d is not None:
        a = d.get("data") or {}
        b = a.get("buckets") or {}
        facts["penagihan"] = {"total_piutang": a.get("total", 0), "belum_jatuh_tempo": b.get("current", 0),
                              "terlambat_1_30_hari": b.get("1-30", 0), "terlambat_31_60_hari": b.get("31-60", 0),
                              "terlambat_61_90_hari": b.get("61-90", 0), "terlambat_lebih_90_hari": b.get(">90", 0),
                              "total_terlambat": sum(v for k, v in b.items() if k != "current")}
    d = await _get(token, "/complaints", {"limit": 1})
    if d is not None:
        c = d.get("counts") or {}
        facts["komplain"] = {"terbuka": c.get("open", 0), "diproses": c.get("in_progress", 0),
                             "melewati_sla": c.get("breached", 0)}
    d = await _get(token, "/projects", {"limit": MAX_PROJECTS})
    if d is not None:
        rows = []
        for p in (d.get("data") or [])[:MAX_PROJECTS]:
            row = {"proyek": p.get("name"), "progres_persen": p.get("construction_progress", 0)}
            cv = await _get(token, f"/construction/project/{p['id']}/curve")
            if cv is not None:
                c = cv.get("data") or {}
                row.update(rencana_persen=c.get("overall_planned"), deviasi_persen=c.get("deviation"),
                           tertinggal=bool(c.get("behind")))
            rows.append(row)
        facts["proyek"] = rows
    d = await _get(token, "/ai/budget-alerts", {"status": "open"})
    if d is not None:
        rows = d.get("data") or []
        facts["anggaran"] = {"peringatan_terbuka": len(rows), "tinggi": sum(1 for r in rows if r["severity"] == "tinggi"),
                             "sedang": sum(1 for r in rows if r["severity"] == "sedang"),
                             "teratas": [{"proyek": r["project_name"], "item": r.get("item_name") or r["category"],
                                          "aturan": budget_guard.RULE_LABEL[r["rule"]], "tingkat": r["severity"]}
                                         for r in rows[:5]]}
    return facts


def facts_text(facts: dict) -> str:
    """Ringkasan angka terbaca manusia (pesan pertama percakapan + cadangan bila Claude gagal)."""
    out = []
    if "penjualan" in facts:
        p = facts["penjualan"]
        out.append(f"Penjualan: {p['lead_baru']} lead baru; saat ini {p['lead_tahap_booking_saat_ini']} lead di tahap booking.")
    if "penagihan" in facts:
        p = facts["penagihan"]
        out.append(f"Penagihan: piutang {rp(p['total_piutang'])}, terlambat {rp(p['total_terlambat'])}.")
    if "komplain" in facts:
        p = facts["komplain"]
        out.append(f"Komplain: {p['terbuka']} terbuka, {p['diproses']} diproses, {p['melewati_sla']} melewati SLA.")
    for r in facts.get("proyek") or []:
        dev = f", deviasi Kurva-S {r['deviasi_persen']} poin" if r.get("deviasi_persen") is not None else ""
        out.append(f"Proyek {r['proyek']}: progres {r['progres_persen']}%{dev}.")
    if "anggaran" in facts:
        p = facts["anggaran"]
        out.append(f"Anggaran: {p['peringatan_terbuka']} peringatan terbuka ({p['tinggi']} tinggi, {p['sedang']} sedang).")
    return "\n".join(f"- {x}" for x in out) or "- Tidak ada data yang bisa Anda akses untuk briefing ini."


async def _narrate(org_id: str, kind: str, facts: dict) -> str:
    from ai.client import get_claude
    try:
        s = await config.get_ai_settings(org_id)
        res = await (await get_claude(org_id)).turn(
            model=s["model_main"], system=[{"type": "text", "text": SYSTEM.format(judul=TITLE[kind].lower())}],
            tools=[], effort="low", max_tokens=MAX_TOKENS,
            messages=[{"role": "user", "content": [{"type": "text", "text": json.dumps(facts, ensure_ascii=False)}]}],
            on_text=None, context={"purpose": "briefing", "kind": kind, "org_id": org_id})
        text = "\n".join(b.get("text", "") for b in res["content"] if b.get("type") == "text").strip()
        if text and res.get("stop_reason") == "end_turn":  # terpotong (max_tokens) / ditolak -> pakai ringkasan angka
            return text
        if text:
            logger.warning("Narasi briefing berhenti (%s); memakai ringkasan angka", res.get("stop_reason"))
    except Exception:  # noqa: BLE001
        logger.warning("Narasi briefing gagal; memakai ringkasan angka", exc_info=True)
    return "Narasi AI tidak tersedia saat ini. Berikut angka dari sistem:\n" + facts_text(facts)


def report_spec(facts: dict, narrative: str) -> dict:
    """Spesifikasi `buat_laporan` yang SEMUA angkanya dari fakta (bukan dari Claude)."""
    parts = []
    if "penjualan" in facts:
        p = facts["penjualan"]
        parts.append({"judul": "Penjualan", "tabel": {"kolom": ["Indikator", "Nilai"], "baris": [
            ["Lead baru (7 hari)", p["lead_baru"]], ["Lead tahap booking saat ini", p["lead_tahap_booking_saat_ini"]],
            ["Lead tahap appointment saat ini", p["lead_tahap_appointment_saat_ini"]]]}})
    if "penagihan" in facts:
        p = facts["penagihan"]
        lab = ["Belum jatuh tempo", "1-30 hari", "31-60 hari", "61-90 hari", "Lebih 90 hari"]
        val = [p["belum_jatuh_tempo"], p["terlambat_1_30_hari"], p["terlambat_31_60_hari"],
               p["terlambat_61_90_hari"], p["terlambat_lebih_90_hari"]]
        parts.append({"judul": "Penagihan (umur piutang, Rp)", "tabel": {"kolom": ["Umur", "Rp"], "baris": [[a, b] for a, b in zip(lab, val)]},
                      "grafik": {"jenis": "batang", "label": lab, "seri": [{"nama": "Piutang", "nilai": val}]}})
    if "komplain" in facts:
        p = facts["komplain"]
        parts.append({"judul": "Komplain", "tabel": {"kolom": ["Status", "Jumlah"], "baris": [
            ["Terbuka", p["terbuka"]], ["Diproses", p["diproses"]], ["Melewati SLA", p["melewati_sla"]]]}})
    if facts.get("proyek"):
        rows = facts["proyek"]
        parts.append({"judul": "Progres proyek (%)", "tabel": {"kolom": ["Proyek", "Progres", "Deviasi Kurva-S"], "baris": [
            [r["proyek"], r["progres_persen"], r.get("deviasi_persen")] for r in rows]},
            "grafik": {"jenis": "batang", "label": [str(r["proyek"]) for r in rows],
                       "seri": [{"nama": "Progres", "nilai": [r["progres_persen"] for r in rows]}]}})
    if "anggaran" in facts:
        p = facts["anggaran"]
        parts.append({"judul": "Anggaran", "tabel": {"kolom": ["Tingkat", "Peringatan terbuka"], "baris": [
            ["Tinggi", p["tinggi"]], ["Sedang", p["sedang"]]]}})
    return {"judul": f"Laporan mingguan {facts['periode']}", "ringkasan": narrative[:1500],
            "bagian": parts or [{"judul": "Data", "teks": "Tidak ada data yang bisa Anda akses."}]}


async def run_for_user(user: dict, *, kind: str) -> dict:
    """Buat satu briefing/laporan untuk `user` -> {"conversation_id"}. Galat dilempar ke pemanggil."""
    if kind not in KINDS:
        raise ValueError("Jenis harus 'pagi' atau 'mingguan'.")
    org = user.get("org_id", ORG_ID)
    facts = await collect_facts(user, kind=kind)
    narrative = await _narrate(org, kind, facts)
    date = datetime.now(WIB).strftime("%d-%m-%Y")
    conv = await conversations.create(org, user["id"], role="copilot", channel="web", title=f"{TITLE[kind]} {date}")
    try:  # gagal di tengah -> percakapan setengah jadi dihapus supaya dedup harian tidak menghalangi pengulangan
        head = f"{TITLE[kind]} {facts['periode']} (angka dari sistem):\n{facts_text(facts)}"
        await conversations.append(conv["id"], {"role": "user", "content": [{"type": "text", "text": head}],
                                                "facts": facts, "meta": {"kind": "briefing_facts", "briefing": kind}})
        text, art_ids = narrative, []
        if kind == "mingguan":  # laporan = teks + RUJUKAN artefak (tanpa pasangan tool_use/tool_result sintetis)
            try:
                from ai import reports
                art = await reports.build_report(org_id=org, conversation_id=conv["id"], created_by=user["id"],
                                                 spec=report_spec(facts, narrative))
                art_ids = [art["id"]]
                text += f"\n\nLaporan '{art['title']}' terlampir (unduh PDF/Excel)."
            except Exception:  # noqa: BLE001 — narasi & angka tetap dikirim tanpa berkas
                logger.exception("Berkas laporan mingguan gagal dibuat")
                text += "\n\nBerkas laporan PDF/Excel gagal dibuat; angka di atas tetap berlaku."
        await conversations.append(conv["id"], {"role": "assistant", "content": [{"type": "text", "text": text}],
                                                "artifact_ids": art_ids})
        await db.ai_conversations.update_one({"id": conv["id"]}, {"$set": {"briefing": {
            "kind": kind, "date": datetime.now(WIB).date().isoformat()}}})
    except Exception:
        await db.ai_messages.delete_many({"conversation_id": conv["id"]})
        await db.ai_conversations.delete_one({"id": conv["id"]})
        raise
    from engine import create_notification
    link = f"/ai?c={conv['id']}"
    n = await create_notification(user_email=user["email"], type="ai_briefing", related_entity_type="ai_conversation",
                                  related_entity_id=conv["id"], org_id=org, title=f"{TITLE[kind]} {date} siap dibaca",
                                  body=narrative.splitlines()[0][:160] if narrative else None)
    if n:
        await db.notifications.update_one({"id": n["id"]}, {"$set": {"link": link}})
    return {"conversation_id": conv["id"]}


async def recipients(org_id: str) -> list:
    import settings_store as ss
    from rbac import can
    roles = await ss.get("ai.briefing_roles", org_id=org_id)
    out = []
    async for u in db.users.find({"org_id": org_id, "role": {"$in": list(roles or [])}, "is_active": {"$ne": False}},
                                 {"_id": 0, "password_hash": 0}):
        if await can(u["role"], "ai_copilot", "use"):
            out.append(u)
    return out


async def already_today(org: str, owner_id: str, kind: str, today: str = None):
    """Briefing jenis ini untuk penerima ini sudah ada hari ini (WIB)? Bidang bertitik -> memakai indeks briefing."""
    return await db.ai_conversations.find_one(
        {"org_id": org, "owner_id": owner_id, "briefing.kind": kind,
         "briefing.date": today or datetime.now(WIB).date().isoformat()}, {"_id": 0, "id": 1})


async def _tick(kind: str, flag: str) -> int:
    done = 0
    try:
        for org in await budget_guard._orgs():
            try:
                if not await budget_guard.ai_ready(org, flag):
                    continue
                today = datetime.now(WIB).date().isoformat()
                for u in await recipients(org):
                    try:
                        if await already_today(org, u["id"], kind, today):
                            continue  # sudah dibuat hari ini (mis. job terpicu ulang)
                        if (await budget.budget_state(org))["state"] == "stop":
                            break  # anggaran habis di tengah putaran: penerima berikutnya tidak memanggil Claude
                        await run_for_user(u, kind=kind)
                        done += 1
                    except Exception:  # noqa: BLE001
                        logger.exception("Briefing %s gagal untuk %s", kind, u.get("email"))
            except Exception:  # noqa: BLE001
                logger.exception("Briefing %s gagal untuk org %s", kind, org)
    except Exception:  # noqa: BLE001
        logger.exception("Job briefing %s gagal", kind)
    return done


async def daily_tick() -> int:
    return await _tick("pagi", "briefing_enabled")


async def weekly_tick() -> int:
    return await _tick("mingguan", "weekly_report_enabled")
