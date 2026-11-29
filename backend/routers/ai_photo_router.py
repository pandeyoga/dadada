"""ai_photo_router — `/api/ai/photo-progress`: analisis foto progres (2e). Izin = lihat konstruksi; usulan tetap
disetujui lewat `/api/ai/actions/{id}/approve` (izin construction.update milik penyetuju)."""
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from ai import photo_progress as pp
from db import db, ORG_ID
from rbac import assert_project_access, require_permission

router = APIRouter(prefix="/ai/photo-progress", tags=["ai"])
_view = require_permission("construction", "view")


class AnalyzeIn(BaseModel):
    log_id: str


@router.post("/analyze")
async def analyze(body: AnalyzeIn, user: dict = Depends(_view)):
    org = user.get("org_id", ORG_ID)
    if not await pp.enabled(org):
        raise HTTPException(400, "Analisis progres dari foto belum diaktifkan di Pengaturan AI.")
    log = await db.construction_logs.find_one({"id": body.log_id, "org_id": org}, {"_id": 0})
    if not log:
        raise HTTPException(404, "Log konstruksi tidak ditemukan.")
    await assert_project_access(log["project_id"], user)
    if not log.get("photo"):
        raise HTTPException(400, "Log ini tidak memiliki foto.")
    if not log.get("phase_id"):
        raise HTTPException(400, "Log ini tidak terkait fase konstruksi.")
    try:
        ins = await pp.analyze_log(log, actor=user["email"], user=user)
    except pp.PhotoError as e:
        raise HTTPException(e.status, e.message)
    ins.pop("_id", None)
    return {"data": ins}


@router.get("")
async def list_insights(project_id: Optional[str] = None, phase_id: Optional[str] = None,
                        user: dict = Depends(_view)):
    org = user.get("org_id", ORG_ID)
    if not (project_id or phase_id):
        raise HTTPException(400, "project_id atau phase_id wajib diisi.")
    q = {"org_id": org}
    if phase_id:
        phase = await db.construction_phases.find_one({"id": phase_id, "org_id": org}, {"_id": 0, "project_id": 1})
        if not phase or (project_id and phase["project_id"] != project_id):
            raise HTTPException(404, "Fase tidak ditemukan.")
        project_id = phase["project_id"]
        q["phase_id"] = phase_id
    await assert_project_access(project_id, user)
    q["project_id"] = project_id
    rows = await db.ai_photo_insights.find(q, {"_id": 0}).sort("created_at", -1).limit(100).to_list(100)
    return {"data": rows}
