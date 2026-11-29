"""ai_photo_router — `/api/ai/photo-progress`: analisis foto progres (2e). Izin = izin KONSTRUKSI (bukan `ai_copilot`):
lihat konstruksi untuk menganalisis & membaca; usulan disetujui lewat `/api/ai/actions/{id}/approve` dengan izin
construction.update milik penyetuju. Foto buku harian & bukti langkah jadwal unit hanya menghasilkan saran."""
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from ai import config, photo_progress as pp
from db import db, ORG_ID
from rbac import assert_project_access, require_permission

router = APIRouter(prefix="/ai/photo-progress", tags=["ai"])
_view = require_permission("construction", "view")


class AnalyzeIn(BaseModel):
    log_id: Optional[str] = None
    diary_id: Optional[str] = None
    build_item_id: Optional[str] = None


@router.get("/status")
async def photo_status(user: dict = Depends(_view)):
    """Apakah tombol "Analisis AI" perlu tampil (dibaca sekali per halaman, tanpa izin Copilot)."""
    org = user.get("org_id", ORG_ID)
    mode = (await config.get_ai_settings(org))["effective_mode"]
    return {"data": {"enabled": await pp.enabled(org) and mode != "off", "effective_mode": mode}}


async def _analyze_log(log_id: str, org: str, user: dict) -> dict:
    log = await db.construction_logs.find_one({"id": log_id, "org_id": org}, {"_id": 0})
    if not log:
        raise HTTPException(404, "Log konstruksi tidak ditemukan.")
    await assert_project_access(log["project_id"], user)
    if not log.get("photo"):
        raise HTTPException(400, "Log ini tidak memiliki foto.")
    if not log.get("phase_id"):
        raise HTTPException(400, "Log ini tidak terkait fase konstruksi.")
    return await pp.analyze_log(log, actor=user["email"], user=user)


@router.post("/analyze")
async def analyze(body: AnalyzeIn, user: dict = Depends(_view)):
    org = user.get("org_id", ORG_ID)
    if sum(bool(x) for x in (body.log_id, body.diary_id, body.build_item_id)) != 1:
        raise HTTPException(400, "Isi salah satu: log_id, diary_id, atau build_item_id.")
    if not await pp.enabled(org):
        raise HTTPException(400, "Analisis progres dari foto belum diaktifkan di Pengaturan AI.")
    try:
        if body.log_id:
            ins = await _analyze_log(body.log_id, org, user)
        else:
            t = await pp.source_target(org, diary_id=body.diary_id, build_item_id=body.build_item_id)
            await assert_project_access(t["project_id"], user)
            ins = await pp.analyze_source(org, t, actor=user["email"])
    except pp.PhotoError as e:
        raise HTTPException(e.status, e.message)
    ins.pop("_id", None)
    return {"data": (await pp.with_actions([ins]))[0]}


@router.get("")
async def list_insights(project_id: Optional[str] = None, phase_id: Optional[str] = None,
                        user: dict = Depends(_view)):
    org = user.get("org_id", ORG_ID)
    if not (project_id or phase_id):
        raise HTTPException(400, "project_id atau phase_id wajib diisi.")
    q = {"org_id": org, "failed": {"$ne": True}}
    if phase_id:
        phase = await db.construction_phases.find_one({"id": phase_id, "org_id": org}, {"_id": 0, "project_id": 1})
        if not phase or (project_id and phase["project_id"] != project_id):
            raise HTTPException(404, "Fase tidak ditemukan.")
        project_id = phase["project_id"]
        q["phase_id"] = phase_id
    await assert_project_access(project_id, user)
    q["project_id"] = project_id
    rows = await db.ai_photo_insights.find(q, {"_id": 0}).sort("created_at", -1).limit(100).to_list(100)
    return {"data": await pp.with_actions(rows)}
