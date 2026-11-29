"""models_construction.py — model request pilar Konstruksi (Slice B): proyek, unit, fase,
progres, QC, material, transaksi stok & opname.

Dipisah dari `models.py` agar berkas itu <= 800 baris (NFR `scripts/validate_compliance.py`).
`models.py` MENG-EKSPOR ULANG seluruh kelas di sini sehingga `from models import ProjectCreate`
tetap bekerja.
"""
from typing import Optional, List
from pydantic import BaseModel

import reference as ref


# ----------------------------- Slice B \u2014 Construction -----------------------------
class ProjectCreate(BaseModel):
    name: str
    code: str = ""
    location: Optional[str] = None
    marketing_office: Optional[str] = None
    members: List[str] = []


class UnitGenerate(BaseModel):
    prefix: str = "A"
    type: ref.UnitTypeReq = "Tipe 45/90"
    price: int
    count: int = 1
    start_index: int = 1


class PhaseCreate(BaseModel):
    project_id: str
    name: str
    weight: int = 10
    planned_pct: int = 0
    order: int = 0
    work_category: Optional[str] = None



class ProgressUpdate(BaseModel):
    progress: int
    note: Optional[str] = None
    photo: Optional[str] = None


class QCCreate(BaseModel):
    project_id: str
    phase_id: Optional[str] = None
    unit_id: Optional[str] = None
    result: ref.QcResultReq
    notes: Optional[str] = None
    photo: Optional[str] = None


class MaterialCreate(BaseModel):
    project_id: str
    code: str = ""
    name: str
    uom: ref.Uom = "unit"
    boq_item_id: Optional[str] = None
    budget_qty: float = 0


class MaterialTxn(BaseModel):
    project_id: str
    material_id: str
    type: ref.StockMovement
    qty: float
    note: Optional[str] = None
    ref: Optional[str] = None


class OpnameCreate(BaseModel):
    project_id: str
    material_id: str
    physical_qty: float
    note: Optional[str] = None
