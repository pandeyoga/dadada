"""Termin skema bayar kontrak (diekstrak dari contracts_engine; tanpa perubahan perilaku).

Tidak mengimpor `contracts_engine` (mencegah siklus); nama publik di-re-export di sana.
"""
import payment_scheme_engine as psx
import settings_store as cfg
from core_utils import new_id, now_iso
from db import db


async def scheme_terms_spec(org: str, scheme: str, contract: dict = None) -> dict:
    """Termin yang berlaku untuk satu kontrak.

    Fase 57A: sumber utamanya adalah **skema tersimpan** yang bisa dikonfigurasi pemakai
    (`payment_scheme_engine`). Termin bawaan di bawah hanya JARING TERAKHIR untuk organisasi
    yang belum pernah menyusun skema apa pun — dan asalnya ikut dikembalikan (`source`)
    supaya layar tidak berpura-pura ini pilihan pemakai.
    """
    if contract is not None:
        hasil = await psx.resolve_for_contract(org, contract)
        doc = hasil.get("scheme")
        if doc:
            return {"code": doc.get("code") or scheme, "name": doc.get("name"),
                    "items": psx.normalize_terms(doc.get("items") or []),
                    "scheme_id": doc.get("id"), "source": hasil.get("source"),
                    "configurable": True}
    spec = await _builtin_spec(org, scheme)
    spec.update({"scheme_id": None, "source": "bawaan sistem", "configurable": False})
    return spec


async def _builtin_spec(org: str, scheme: str) -> dict:
    """Termin bawaan menurut dokumen owner (jaring terakhir Fase 53, lihat `scheme_terms_spec`)."""
    if scheme == "cash_keras":
        dp = float(await cfg.get("payment.cash.dp_pct", org_id=org) or 80)
        days = int(await cfg.get("payment.cash.payoff_days_after_completion", org_id=org) or 30)
        grace = int(await cfg.get("payment.cash.payoff_grace_days", org_id=org) or 7)
        return {"code": "cash_keras", "name": f"Cash keras (DP {dp:g}% + pelunasan)",
                "items": [
                    {"label": f"DP tahap pertama {dp:g}%", "basis": "percent", "value": dp,
                     "due_offset_days": 0, "due_rule": "sebelum pembangunan dimulai"},
                    {"label": f"Pelunasan {100 - dp:g}%", "basis": "percent",
                     "value": 100 - dp, "due_offset_days": 180,
                     "due_rule": (f"maks {days} hari sejak pemberitahuan pembangunan 100% "
                                  f"(perpanjangan {grace} hari)"), "event": True}]}
    if scheme == "cash_bertahap":
        dp = float(await cfg.get("payment.staged.dp_pct", org_id=org) or 80)
        n = int(await cfg.get("payment.staged.installment_count", org_id=org) or 6)
        day = int(await cfg.get("payment.staged.due_day", org_id=org) or 7)
        grace = int(await cfg.get("payment.staged.grace_day", org_id=org) or 20)
        sisa = 100 - dp
        items = [{"label": f"DP tahap pertama {dp:g}%", "basis": "percent", "value": dp,
                  "due_offset_days": 0, "due_rule": "sebelum pembangunan dimulai"}]
        for i in range(1, n + 1):
            items.append({"label": f"Cicilan {i}/{n}", "basis": "percent",
                          "value": round(sisa / n, 4), "due_offset_days": 30 * i,
                          "due_rule": (f"tanggal {day} tiap bulan · toleransi s/d "
                                       f"tanggal {grace}")})
        return {"code": "cash_bertahap",
                "name": f"Cash bertahap (DP {dp:g}% + {n}× cicilan)", "items": items}
    dp = float(await cfg.get("payment.kpr.dp_pct", org_id=org) or 0)
    items = []
    if dp > 0:
        items.append({"label": f"Uang muka (DP) {dp:g}%", "basis": "percent", "value": dp,
                      "due_offset_days": 0, "due_rule": "sebelum akad kredit"})
    items.append({"label": f"Pencairan KPR {100 - dp:g}%", "basis": "percent",
                  "value": 100 - dp, "due_offset_days": 45, "payer": "bank",
                  "due_rule": "setelah akad kredit (dana masuk dari bank)", "event": True})
    return {"code": "kpr", "name": f"KPR (DP {dp:g}% + pencairan bank)", "items": items}


async def ensure_payment_scheme(org: str, scheme: str) -> dict:
    """Jaring terakhir: sediakan skema bawaan untuk satu JENIS bila belum ada satu pun.

    Fase 57A mengubah aturan penting di sini: bila skema dengan kode ini SUDAH ADA, ia
    dikembalikan **apa adanya** dan tidak pernah ditimpa lagi. Sebelumnya setiap kali
    kontrak diaktifkan termin ditulis ulang dari termin bawaan — yang berarti setiap
    penyuntingan skema oleh pemakai akan hilang diam-diam pada aktivasi kontrak berikutnya.
    """
    doc = await db.payment_schemes.find_one({"org_id": org, "code": scheme}, {"_id": 0})
    if doc:
        return doc
    spec = await _builtin_spec(org, scheme)
    ts = now_iso()
    doc = {"id": new_id(), "org_id": org, "code": scheme, "name": spec["name"],
           "kind": scheme, "items": psx.normalize_terms(spec["items"]),
           "active": True, "is_default": False, "applies_project_ids": [],
           "source": "DOC", "created_by": "system", "created_at": ts, "updated_at": ts}
    await db.payment_schemes.insert_one(dict(doc))
    doc.pop("_id", None)
    return doc
