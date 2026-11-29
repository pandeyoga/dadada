"""ai_kpr_router — cek berkas pra-KPR dari foto oleh staf (`/api/ai/kpr-precheck`, Estora AI tahap 2d)."""
from typing import List, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile

import settings_store as ss
import storage
from ai import config, kpr_precheck as kp
from db import db, ORG_ID
from rbac import audit_log, is_scoped_sales, require_permission

router = APIRouter(prefix="/ai", tags=["ai-kpr"])
_use = require_permission("ai_copilot", "use")


def _org(u: dict) -> str:
    return u.get("org_id", ORG_ID)


async def _owner(user: dict, lead_id: Optional[str], customer_id: Optional[str]) -> tuple:
    """Pastikan tepat satu lead/pelanggan yang boleh dilihat pengguna -> (owner_type, id)."""
    if bool(lead_id) == bool(customer_id):
        raise HTTPException(400, "Isi lead_id atau customer_id (salah satu).")
    org = _org(user)
    if lead_id:
        lead = await db.leads.find_one({"id": lead_id, "org_id": org}, {"_id": 0, "assigned_to": 1})
        if not lead:
            raise HTTPException(404, "Lead tidak ditemukan")
        if is_scoped_sales(user) and lead.get("assigned_to") != user.get("email"):
            raise HTTPException(403, "Akses ditolak: bukan lead Anda")
        return "lead", lead_id
    if not await db.customers.find_one({"id": customer_id, "org_id": org}, {"_id": 1}):
        raise HTTPException(404, "Customer tidak ditemukan")
    return "customer", customer_id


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
    for name, ct, data in blobs:  # berkas asli disimpan sebagai milik lead/pelanggan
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
    return {"data": await kp.history(_org(user), lead_id=lead_id, customer_id=customer_id)}
