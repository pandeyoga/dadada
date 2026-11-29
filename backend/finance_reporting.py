"""Aging AR/AP + ringkasan keuangan — dipisah dari finance_engine.py demi batas NFR 800 baris.
Diekspos ulang lewat `finance_engine.*` supaya pemanggil lama tidak berubah.
"""
from datetime import datetime

from db import db, ORG_ID
from core_utils import now
from finance_engine import WORKSHEET_NOTE, deposits_total


def _days_overdue(due_iso) -> int:
    if not due_iso:
        return 0
    try:
        due = datetime.fromisoformat(due_iso)
        # Ensure due is timezone-aware (assume UTC if naive)
        if due.tzinfo is None:
            from datetime import timezone
            due = due.replace(tzinfo=timezone.utc)
    except Exception:
        return 0
    return (now() - due).days


def bucketize(entries) -> dict:
    """entries: list of (due_date_iso, outstanding)."""
    buckets = {"current": 0, "1-30": 0, "31-60": 0, "61-90": 0, ">90": 0}
    total = 0
    for due, out in entries:
        out = int(out or 0)
        if out <= 0:
            continue
        total += out
        d = _days_overdue(due)
        if d <= 0:
            buckets["current"] += out
        elif d <= 30:
            buckets["1-30"] += out
        elif d <= 60:
            buckets["31-60"] += out
        elif d <= 90:
            buckets["61-90"] += out
        else:
            buckets[">90"] += out
    return {"buckets": buckets, "total": total}


async def ar_aging(org_id=ORG_ID) -> dict:
    invoices = await db.ar_invoices.find({"org_id": org_id}, {"_id": 0}).to_list(2000)
    entries, total_value = [], 0
    for inv in invoices:
        total_value += inv.get("total", 0)
        for it in inv.get("items", []):
            entries.append((it.get("due_date"), it["amount"] - it.get("paid_amount", 0)))
    agg = bucketize(entries)
    # FIN-03 (K-5): rumus lama `sisa/total×90` BUKAN DSO. Dinamai jujur: porsi belum tertagih.
    outstanding_pct = round(agg["total"] / total_value * 100, 1) if total_value else 0.0
    return {**agg, "outstanding_pct": outstanding_pct, "total_value": total_value}


async def ap_aging(org_id=ORG_ID) -> dict:
    """Umur utang usaha: hanya tagihan yang SUDAH disetujui (= saldo 2-1100 di buku besar).

    Tagihan `pending_approval` belum menjadi utang — dilaporkan terpisah (`pending_value`)
    supaya angka AP outstanding di dasbor sama dengan Utang Usaha di neraca.
    """
    bills = await db.ap_invoices.find({"org_id": org_id}, {"_id": 0}).to_list(2000)
    approved = [b for b in bills if b.get("status") in ("approved", "partial", "paid")]
    entries = [(b.get("due_date"), int(b.get("net", 0)) - int(b.get("paid", 0)))
               for b in approved if b.get("status") != "paid"]
    agg = bucketize(entries)
    retention_held = sum(int(b.get("retention_held", 0) or 0) for b in approved
                         if not b.get("retention_released"))
    pending = [b for b in bills if b.get("status") == "pending_approval"]
    return {**agg, "retention_held": retention_held,
            "pending_value": sum(int(b.get("net", 0)) for b in pending),
            "pending_count": len(pending)}


async def finance_summary(org_id=ORG_ID) -> dict:
    ar = await ar_aging(org_id)
    ap = await ap_aging(org_id)
    liabs = await db.contract_liabilities.find({"org_id": org_id}, {"_id": 0}).to_list(2000)
    revs = await db.revenue_recognitions.find({"org_id": org_id}, {"_id": 0}).to_list(2000)
    contract_liability = sum(l.get("balance", 0) for l in liabs)
    revenue_recognized = sum(r.get("revenue", 0) for r in revs)
    ar_overdue = ar["buckets"]["1-30"] + ar["buckets"]["31-60"] + ar["buckets"]["61-90"] + ar["buckets"][">90"]
    return {
        "ar_outstanding": ar["total"], "ar_buckets": ar["buckets"],
        "ar_outstanding_pct": ar["outstanding_pct"], "ar_total_value": ar["total_value"],
        "ar_overdue": ar_overdue,
        "ap_outstanding": ap["total"], "ap_buckets": ap["buckets"], "ap_retention_held": ap["retention_held"],
        "ap_pending_value": ap["pending_value"],
        "contract_liability": contract_liability, "revenue_recognized": revenue_recognized,
        "customer_deposits": await deposits_total(org_id),
        "counts": {
            "ar_invoices": await db.ar_invoices.count_documents({"org_id": org_id}),
            "ap_pending": await db.ap_invoices.count_documents({"org_id": org_id, "status": "pending_approval"}),
            "commissions_pending": await db.commissions.count_documents({"org_id": org_id, "status": "pending"}),
        },
        "worksheet_note": WORKSHEET_NOTE,
    }
