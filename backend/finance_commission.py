"""Komisi (tiered) — dipisah dari finance_engine.py demi batas NFR 800 baris.
Diekspos ulang lewat `finance_engine.*` supaya pemanggil lama tidak berubah.
"""
from db import db, ORG_ID
from core_utils import new_id, now_iso
from engine import emit
from finance_engine import notify_finance, get_default_commission_scheme, get_finance_config, compute_taxes


def compute_commission_amount(base: int, tiers: list):
    """Bracket-based: pilih tier yang mencakup 'base', terapkan rate ke seluruh base."""
    base = int(base or 0)
    rate = 0.0
    for t in sorted(tiers, key=lambda x: x.get("min_amount", 0)):
        mn = t.get("min_amount", 0)
        mx = t.get("max_amount")
        if base >= mn and (mx is None or base <= mx):
            rate = t.get("rate_pct", 0)
            break
    return round(base * rate / 100), rate


async def create_commission_for_deal(deal: dict, scheme_id=None, org_id=ORG_ID, trigger="booked") -> dict:
    """Hitung komisi bila skema (default/terpilih) trigger cocok. Idempotent per deal."""
    scheme = None
    if scheme_id:
        scheme = await db.commission_schemes.find_one({"id": scheme_id, "org_id": org_id}, {"_id": 0})
    if not scheme:
        scheme = await get_default_commission_scheme(org_id)
    if not scheme or scheme.get("trigger") != trigger:
        return None
    if await db.commissions.find_one({"org_id": org_id, "deal_id": deal["id"]}, {"_id": 0}):
        return None
    price = int(deal.get("price", 0))
    basis = scheme.get("basis", "price")
    if basis == "net":
        config = await get_finance_config(org_id)
        base = price - compute_taxes(price, config)["ppn"]
    elif basis == "dp":
        liab = await db.contract_liabilities.find_one({"org_id": org_id, "deal_id": deal["id"]}, {"_id": 0})
        base = (liab or {}).get("balance", 0)
    else:
        base = price
    amount, rate = compute_commission_amount(base, scheme.get("tiers", []))
    ts = now_iso()
    unit = await db.units.find_one({"id": deal.get("unit_id")}, {"_id": 0, "code": 1}) or {}
    doc = {
        "id": new_id(), "org_id": org_id, "deal_id": deal["id"], "unit_id": deal.get("unit_id"),
        "unit_code": unit.get("code"), "scheme_id": scheme.get("id"), "scheme_name": scheme.get("name"),
        "assigned_to": deal.get("assigned_to"), "basis": basis, "base": int(base),
        "rate_pct": rate, "amount": int(amount), "trigger": trigger, "status": "pending",
        "created_at": ts, "updated_at": ts, "approved_by": None, "approved_at": None}
    await db.commissions.insert_one(dict(doc))
    await emit("commission.created", "deal", deal["id"], {"amount": amount}, org_id=org_id)
    await notify_finance(org_id, "Komisi dihitung",
                         f"Komisi Rp {amount:,} ({rate}%) untuk {deal.get('assigned_to') or '-'}.",
                         "finance", "deal", deal["id"], extra_emails=[deal.get("assigned_to")])
    doc.pop("_id", None)
    return doc


async def approve_commission(commission_id, approver, org_id=ORG_ID) -> dict:
    com = await db.commissions.find_one({"id": commission_id, "org_id": org_id}, {"_id": 0})
    if not com:
        raise ValueError("Komisi tidak ditemukan.")
    if com.get("status") == "approved":
        return com
    ts = now_iso()
    await db.commissions.update_one({"id": commission_id},
        {"$set": {"status": "approved", "approved_by": approver, "approved_at": ts, "updated_at": ts}})
    await emit("commission.approved", "deal", com.get("deal_id"), {}, org_id=org_id)
    await notify_finance(org_id, "Komisi disetujui",
                         f"Komisi Rp {com.get('amount', 0):,} disetujui.", "finance",
                         "deal", com.get("deal_id"), extra_emails=[com.get("assigned_to")])
    return await db.commissions.find_one({"id": commission_id, "org_id": org_id}, {"_id": 0})


async def pay_commission(commission_id, payer, org_id=ORG_ID, cash_account_id=None) -> dict:
    """Bayarkan komisi yang sudah disetujui (approved -> paid). Idempotent."""
    com = await db.commissions.find_one({"id": commission_id, "org_id": org_id}, {"_id": 0})
    if not com:
        raise ValueError("Komisi tidak ditemukan.")
    if com.get("status") == "paid":
        return com
    if com.get("status") != "approved":
        raise ValueError("Komisi harus disetujui terlebih dahulu sebelum dibayar.")
    import cash_bank as _cb
    cash_code = await _cb.resolve_code(org_id, cash_account_id, "1-1200")
    cash_acc = await _cb.account_by_code(org_id, cash_code)
    cash_account_id = (cash_acc or {}).get("id")
    ts = now_iso()
    await db.commissions.update_one({"id": commission_id},
        {"$set": {"status": "paid", "paid_by": payer, "paid_at": ts, "updated_at": ts,
                  "cash_account_id": cash_account_id,
                  "cash_account_name": (cash_acc or {}).get("name")}})
    await emit("commission.paid", "commission", commission_id,
               {"amount": int(com.get("amount", 0)), "cash_account_id": cash_account_id},
               org_id=org_id)
    await notify_finance(org_id, "Komisi dibayar",
                         f"Komisi Rp {com.get('amount', 0):,} telah dibayarkan.", "finance",
                         "deal", com.get("deal_id"), extra_emails=[com.get("assigned_to")])
    return await db.commissions.find_one({"id": commission_id, "org_id": org_id}, {"_id": 0})
