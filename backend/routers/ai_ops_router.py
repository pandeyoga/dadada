"""ai_ops_router — `/api/ai`: briefing sekarang (2b) dan peringatan anggaran (2c)."""
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

import settings_store as ss
from ai import briefing, budget, config
from core_utils import now_iso
from db import db, ORG_ID
from rbac import audit_log, project_query, require_permission

router = APIRouter(prefix="/ai", tags=["ai"])
_use = require_permission("ai_copilot", "use")
_view = require_permission("budget", "view")
_edit = require_permission("budget", "update")
HIDE = {"_id": 0, "org_id": 0}


class RunIn(BaseModel):
    kind: Literal["pagi", "mingguan"]


FLAG = {"pagi": "ai.briefing_enabled", "mingguan": "ai.weekly_report_enabled"}


@router.post("/briefing/run-now")
async def run_now(body: RunIn, user: dict = Depends(_use)):
    """Buat briefing sekarang untuk diri sendiri: hanya bila fiturnya menyala; satu per jenis per hari (WIB) —
    panggilan berikutnya mengembalikan percakapan yang sudah ada (tanpa memanggil Claude lagi)."""
    org = user.get("org_id", ORG_ID)
    if not await ss.get(FLAG[body.kind], org_id=org):
        raise HTTPException(409, "Fitur briefing ini belum diaktifkan di Pengaturan AI.")
    if (await config.get_ai_settings(org))["effective_mode"] == "off":
        raise HTTPException(409, "Estora AI sedang nonaktif.")
    if (await budget.budget_state(org))["state"] == "stop":
        raise HTTPException(409, "Anggaran AI bulan ini sudah habis.")
    done = await briefing.already_today(org, user["id"], body.kind)
    if done:
        return {"data": {"conversation_id": done["id"], "existing": True}}
    return {"data": await briefing.run_for_user(user, kind=body.kind)}


async def _project_ids(user: dict) -> list:
    rows = await db.projects.find(project_query(user, {}), {"_id": 0, "id": 1}).to_list(1000)
    return [r["id"] for r in rows]


@router.get("/budget-alerts")
async def list_alerts(project_id: Optional[str] = None, status: Optional[str] = None, user: dict = Depends(_view)):
    q = {"org_id": user.get("org_id", ORG_ID), "rule": {"$exists": True}, "project_id": {"$in": await _project_ids(user)}}
    if project_id:
        if project_id not in q["project_id"]["$in"]:
            raise HTTPException(403, "Akses ditolak untuk proyek ini")
        q["project_id"] = project_id
    if status:
        if status not in ("open", "ack", "resolved"):
            raise HTTPException(400, "Status harus open, ack, atau resolved.")
        q["status"] = status
    rows = await db.ai_budget_alerts.find(q, HIDE).sort("created_at", -1).to_list(500)
    rows.sort(key=lambda r: r["severity"] != "tinggi")  # tinggi dulu, urutan waktu tetap (sort stabil)
    return {"data": rows}


async def _transition(alert_id: str, to: str, allowed: tuple, user: dict) -> dict:
    org = user.get("org_id", ORG_ID)
    a = await db.ai_budget_alerts.find_one({"id": alert_id, "org_id": org, "rule": {"$exists": True}}, HIDE)
    if not a or a["project_id"] not in await _project_ids(user):
        raise HTTPException(404, "Peringatan tidak ditemukan.")
    if a["status"] not in allowed:
        raise HTTPException(409, f"Peringatan sudah berstatus {a['status']}.")
    patch = {"status": to, f"{to}_by": user["email"], f"{to}_at": now_iso()}
    await db.ai_budget_alerts.update_one({"id": alert_id}, {"$set": patch})
    await audit_log(user, f"ai_budget_alert_{to}", "ai_budget_alerts", alert_id, {"rule": a["rule"]})
    return {**a, **patch}


@router.post("/budget-alerts/{alert_id}/ack")
async def ack_alert(alert_id: str, user: dict = Depends(_edit)):
    return {"data": await _transition(alert_id, "ack", ("open",), user)}


@router.post("/budget-alerts/{alert_id}/resolve")
async def resolve_alert(alert_id: str, user: dict = Depends(_edit)):
    return {"data": await _transition(alert_id, "resolved", ("open", "ack"), user)}
