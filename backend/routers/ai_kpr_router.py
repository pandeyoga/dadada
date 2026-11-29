"""ai_kpr_router — cek berkas pra-KPR dari foto oleh staf (`/api/ai/kpr-precheck`, Estora AI tahap 2d).

Izin: `ai_copilot.use` + boleh MELIHAT lead/pelanggan itu (leads.view / customers.view + cakupan sales), sama
dengan `GET /leads/{id}` & `GET /customers/{cid}`. Fitur mati, AI mati, atau anggaran AI `stop` -> 409 sebelum
berkas apa pun disimpan."""
import asyncio
from typing import List, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile

import photo_utils
import settings_store as ss
import storage
from ai import budget, config, kpr_precheck as kp
from db import ORG_ID
from rbac import audit_log, require_permission

router = APIRouter(prefix="/ai", tags=["ai-kpr"])
_use = require_permission("ai_copilot", "use")
MAX_DIM = 2400  # cukup untuk membaca teks dokumen; foto dikompres ulang sekaligus membuang EXIF/GPS


def _org(u: dict) -> str:
    return u.get("org_id", ORG_ID)


async def _owner(user: dict, lead_id: Optional[str], customer_id: Optional[str]) -> tuple:
    try:
        return await kp.owner_access(user, lead_id=lead_id, customer_id=customer_id)
    except kp.PrecheckError as e:
        raise HTTPException(e.status, e.message)


async def _strip(data: bytes, ct: str) -> tuple:
    """Foto KTP/KK tidak disimpan bersama metadata lokasi: dikodekan ulang tanpa EXIF (PDF dibiarkan)."""
    if ct not in kp.IMAGE_TYPES or ct == "image/gif":
        return data, ct
    opt = await asyncio.to_thread(photo_utils.optimize, data, max_dim=MAX_DIM, quality=90)
    return (opt["data"], opt["content_type"]) if opt else (data, ct)


@router.post("/kpr-precheck")
async def create_precheck(files: List[UploadFile] = File(...), profile: str = Form("karyawan"),
                          lead_id: Optional[str] = Form(None), customer_id: Optional[str] = Form(None),
                          user: dict = Depends(_use)):
    org = _org(user)
    _, owner_id = await _owner(user, lead_id, customer_id)
    if not await ss.get("ai.kpr_precheck_enabled", org_id=org):
        raise HTTPException(409, "Cek berkas KPR (AI) belum diaktifkan di Pengaturan AI.")
    if (await config.get_ai_settings(org))["effective_mode"] == "off":
        raise HTTPException(409, "Estora AI sedang dimatikan.")
    if (await budget.budget_state(org))["state"] == "stop":
        raise HTTPException(409, "Anggaran Estora AI bulan ini habis.")
    if profile not in kp.PROFILES:
        raise HTTPException(400, "Profil harus karyawan atau wiraswasta.")
    if not files or len(files) > kp.MAX_FILES:
        raise HTTPException(400, f"Kirim 1 sampai {kp.MAX_FILES} berkas.")
    blobs, total = [], 0
    for f in files:
        data = await f.read(kp.MAX_TOTAL_BYTES + 1)
        total += len(data)
        if total > kp.MAX_TOTAL_BYTES:
            raise HTTPException(413, "Total ukuran berkas melebihi 8 MB.")
        ct = (f.content_type or "").lower()
        if not data or ct not in kp.ACCEPTED:
            raise HTTPException(400, "Hanya foto (JPG/PNG/WebP/GIF) atau PDF yang bisa diperiksa.")
        blobs.append((f.filename or "berkas", ct, data))
    entries = []
    for name, ct, data in blobs:  # berkas asli disimpan sebagai milik lead/pelanggan (unduh: hanya yang boleh melihatnya)
        data, ct = await _strip(data, ct)
        rec = await storage.save_file(data=data, filename=name, content_type=ct, org_id=org, owner_type="kpr_precheck",
                                      owner_id=owner_id, uploaded_by=user.get("email"), tag="kpr_precheck", optimize=False)
        entries.append({"file_id": rec["id"], "content_type": ct, "data": data})
    try:
        out = await kp.run(org_id=org, files=entries, profile=profile, lead_id=lead_id, customer_id=customer_id,
                           source="staff", actor=user.get("email") or "")
    except kp.PrecheckError as e:
        raise HTTPException(e.status, e.message)
    await audit_log(user, "kpr_precheck", "ai_kpr_prechecks", out["id"], {"files": len(entries), "status": out["status"]})
    return {"data": out}


@router.get("/kpr-precheck")
async def list_prechecks(lead_id: Optional[str] = None, customer_id: Optional[str] = None, user: dict = Depends(_use)):
    await _owner(user, lead_id, customer_id)
    enabled = bool(await ss.get("ai.kpr_precheck_enabled", org_id=_org(user)))
    return {"data": await kp.history(_org(user), lead_id=lead_id, customer_id=customer_id), "enabled": enabled}
