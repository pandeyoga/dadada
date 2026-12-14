"""Tulis koleksi A (cakupan, operator, buku, ketentuan, staf). Status lewat `platform_data.transitions`."""

from __future__ import annotations

import uuid
from dataclasses import replace
from datetime import date
from typing import Any, Literal

from platform_data import bizdate, crypto, errors, outbox, repo, transitions
from pydantic import BaseModel, ConfigDict, Field, field_validator

from estate.adapters import staff_auth, units
from estate.identity import queries
from estate.identity.models import (
    BOOKS,
    ESTATES,
    OPERATORS,
    SCOPE_LOCKS,
    SCOPES,
    STAFF,
    TERMS,
    BankAccount,
    BasisDoc,
    EstateOperator,
    EstateScope,
    LedgerBook,
    OperatorTerm,
    ScopeLock,
    StaffAssignment,
    StaffRole,
    TaxProfile,
    TaxSettings,
)

_STRICT = ConfigDict(extra="forbid", strict=True)
_DATE = r"^\d{4}-(0[1-9]|1[0-2])-(0[1-9]|[12]\d|3[01])$"
PPN_BP = 1200


def _at(ctx: repo.Ctx, estate_id: str) -> repo.Ctx:
    return replace(ctx, estate_id=estate_id)


async def _estate(ctx: repo.Ctx, estate_id: str, session: Any) -> dict:
    est = await repo.scoped(ESTATES, ctx).get(estate_id, session=session)
    if est is None:
        raise errors.NotFound("Kawasan tidak ditemukan.")
    return est


def _check_dates(valid_from: str, valid_to: str | None) -> None:
    try:
        d1 = date.fromisoformat(valid_from)
        d2 = date.fromisoformat(valid_to) if valid_to else None
    except ValueError:
        raise errors.InvalidRequest("Tanggal tidak valid.") from None
    if d2 is not None and d2 < d1:
        raise errors.InvalidRequest("Tanggal berakhir tidak boleh sebelum tanggal mulai.")


# --- cakupan --------------------------------------------------------------------------------------


async def create_scope(ctx: repo.Ctx, estate_id: str, cluster_id: str | None, *, session: Any) -> dict:
    """Cakupan baru untuk proyek kawasan (D-10). Dua penulis bersamaan saling konflik lewat dokumen
    kunci per proyek (DD-33); bentrok proyek-utuh vs cluster ditolak `ScopeConflict`."""
    est = await _estate(ctx, estate_id, session)
    if est["status"] == "archived":
        raise errors.InvalidRequest("Kawasan sudah diarsipkan.")
    project_id = est["project_id"]
    if cluster_id is not None and not await units.cluster_exists(
        ctx.org_id, project_id, cluster_id, session=session
    ):
        raise errors.NotFound("Cluster tidak ditemukan.")

    locks = repo.scoped(SCOPE_LOCKS, ctx)
    now = bizdate.now_utc()
    found = await locks.find({"project_id": project_id}, limit=1, session=session)
    if found:
        await locks.patch(
            found[0]["id"], {"touched_at": now}, expected_version=found[0]["version"], session=session
        )
    else:
        await locks.insert(ScopeLock(project_id=project_id, touched_at=now), session=session)

    scopes = repo.scoped(SCOPES, _at(ctx, estate_id))
    active = await scopes.find({"project_id": project_id, "status": "active"}, session=session)
    whole = cluster_id is None
    if active and (whole or any(a["cluster_id"] is None for a in active)):
        raise errors.ScopeConflict()
    doc = await scopes.insert(
        EstateScope(
            project_id=project_id,
            cluster_id=cluster_id,
            cluster_key=cluster_id or "*",
            valid_from=now,
        ),
        session=session,
    )
    await outbox.publish(
        session,
        org_id=ctx.org_id,
        topic="scope.created",
        aggregate={"type": "estate_scope", "id": doc["id"]},
        payload={"scope_id": doc["id"], "estate_id": estate_id, "project_id": project_id},
        dedup_key=f"scope.created:{doc['id']}",
    )
    return doc


async def end_scope(ctx: repo.Ctx, estate_id: str, scope_id: str, version: int, *, session: Any) -> dict:
    return await transitions.transition(
        repo.scoped(SCOPES, _at(ctx, estate_id)),
        scope_id,
        field="status",
        from_states=["active"],
        to_state="ended",
        expected_version=version,
        set_fields={"valid_to": bizdate.now_utc()},
        session=session,
    )


# --- operator dan rekening ------------------------------------------------------------------------


class TaxProfileIn(BaseModel):
    model_config = _STRICT
    is_pkp: bool
    pkp_since: str | None = Field(None, pattern=_DATE)
    npwp: str | None = Field(None, pattern=r"^\d{15,16}$")


class BankAccountIn(BaseModel):
    """Nomor rekening polos hanya ada di model input ini; yang tersimpan terenkripsi."""

    model_config = _STRICT
    bank_code: str = Field(min_length=2, max_length=12)
    number: str = Field(pattern=r"^\d{5,20}$", repr=False)
    holder_name: str = Field(min_length=1, max_length=120)
    purpose: Literal["collection", "refund_payout", "expense"]


class OperatorIn(BaseModel):
    model_config = _STRICT
    kind: Literal["developer", "badan_pengelola", "ppprs", "paguyuban", "vendor"]
    legal_name: str = Field(min_length=1, max_length=160)
    tax_profile: TaxProfileIn
    bank_accounts: list[BankAccountIn] = Field(default_factory=list, max_length=10)


def _bank(data: BankAccountIn) -> BankAccount:
    return BankAccount(
        id=str(uuid.uuid4()),
        bank_code=data.bank_code,
        number_masked=crypto.mask_tail(data.number),
        number_enc=crypto.encrypt(data.number),
        holder_name=data.holder_name,
        purpose=data.purpose,
    )


def _tax_profile(data: TaxProfileIn) -> TaxProfile:
    return TaxProfile(
        is_pkp=data.is_pkp,
        pkp_since=data.pkp_since,
        npwp_masked=crypto.mask_tail(data.npwp) if data.npwp else None,
        npwp_enc=crypto.encrypt(data.npwp) if data.npwp else None,
    )


async def create_operator(ctx: repo.Ctx, data: OperatorIn, *, session: Any) -> dict:
    model = EstateOperator(
        kind=data.kind,
        legal_name=data.legal_name,
        tax_profile=_tax_profile(data.tax_profile),
        bank_accounts=[_bank(b) for b in data.bank_accounts],
    )
    return await repo.scoped(OPERATORS, ctx).insert(model, session=session)


async def add_bank_account(
    ctx: repo.Ctx, operator_id: str, data: BankAccountIn, version: int, *, session: Any
) -> dict:
    ops = repo.scoped(OPERATORS, ctx)
    op = await ops.get(operator_id, session=session)
    if op is None:
        raise errors.NotFound("Operator tidak ditemukan.")
    if len(op["bank_accounts"]) >= 10:
        raise errors.LimitReached("Rekening operator maksimal 10.")
    accounts = [*op["bank_accounts"], _bank(data).model_dump()]
    return await ops.patch(
        operator_id, {"bank_accounts": accounts}, expected_version=version, session=session
    )


# --- buku dan ketentuan ---------------------------------------------------------------------------


async def create_book(
    ctx: repo.Ctx,
    estate_id: str,
    operator_id: str,
    code: str,
    tax: TaxSettings | None,
    *,
    session: Any,
) -> dict:
    est = await _estate(ctx, estate_id, session)
    op = await repo.scoped(OPERATORS, ctx).get(operator_id, session=session)
    if op is None:
        raise errors.NotFound("Operator tidak ditemukan.")
    if tax is None:
        pkp = op["tax_profile"]["is_pkp"]
        tax = TaxSettings(
            is_pkp=pkp,
            price_includes_ppn=False,
            ppn_rate_bp=PPN_BP if pkp else 0,
            dpp_method="nilai_lain_11_12",
            effective_from=est.get("go_live_period") or bizdate.estate_today(est)[:7],
        )
    try:
        model = LedgerBook(operator_id=operator_id, code=code, tax_settings=tax)
    except ValueError:
        raise errors.InvalidRequest("Kode buku tidak valid.") from None
    return await repo.scoped(BOOKS, _at(ctx, estate_id)).insert(model, session=session)


class TermIn(BaseModel):
    model_config = _STRICT
    operator_id: str = Field(min_length=1)
    book_id: str = Field(min_length=1)
    valid_from: str = Field(pattern=_DATE)
    valid_to: str | None = Field(None, pattern=_DATE)
    scope_services: list[str] = Field(default_factory=list, max_length=20)
    basis_doc: BasisDoc


async def create_term(ctx: repo.Ctx, estate_id: str, data: TermIn, *, session: Any) -> dict:
    await _estate(ctx, estate_id, session)
    _check_dates(data.valid_from, data.valid_to)
    ectx = _at(ctx, estate_id)
    if await repo.scoped(OPERATORS, ctx).get(data.operator_id, session=session) is None:
        raise errors.NotFound("Operator tidak ditemukan.")
    book = await repo.scoped(BOOKS, ectx).get(data.book_id, session=session)
    if book is None:
        raise errors.NotFound("Buku tidak ditemukan.")
    if book["operator_id"] != data.operator_id:
        raise errors.InvalidRequest("Buku bukan milik operator ini.")
    model = OperatorTerm(**data.model_dump())
    return await repo.scoped(TERMS, ectx).insert(model, session=session)


# --- penugasan staf -------------------------------------------------------------------------------


class AssignmentIn(BaseModel):
    model_config = _STRICT
    user_id: str = Field(min_length=1)
    roles: list[StaffRole] = Field(min_length=1, max_length=4)
    valid_from: str | None = Field(None, pattern=_DATE)
    valid_until: str | None = Field(None, pattern=_DATE)

    @field_validator("roles")
    @classmethod
    def _unique(cls, v: list[str]) -> list[str]:
        if len(set(v)) != len(v):
            raise ValueError("roles tidak boleh ganda")
        return v


async def put_staff(ctx: repo.Ctx, estate_id: str, items: list[AssignmentIn], *, session: Any) -> list[dict]:
    """Ganti-himpunan: staf aktif di luar `items` diakhiri, sisanya dibuat atau diperbarui.
    Semuanya satu transaksi pemanggil; user asing (bukan staf org) membatalkan seluruhnya."""
    est = await _estate(ctx, estate_id, session)
    ids = [i.user_id for i in items]
    if len(set(ids)) != len(ids):
        raise errors.InvalidRequest("Satu staf hanya boleh muncul sekali.")
    for it in items:
        _check_dates(it.valid_from or "1970-01-01", it.valid_until)
        if not await staff_auth.staff_user_exists(ctx.org_id, it.user_id, session=session):
            raise errors.NotFound("Staf tidak ditemukan.")

    today = bizdate.estate_today(est)
    repo_ = repo.scoped(STAFF, _at(ctx, estate_id))
    current = {d["user_id"]: d for d in await repo_.find({"status": "active"}, session=session)}
    for uid, doc in current.items():
        if uid not in ids:
            await transitions.transition(
                repo_,
                doc["id"],
                field="status",
                from_states=["active"],
                to_state="ended",
                expected_version=doc["version"],
                set_fields={"valid_until": doc.get("valid_until") or today},
                session=session,
            )
    out: list[dict] = []
    for it in items:
        doc = current.get(it.user_id)
        if doc is None:
            model = StaffAssignment(
                user_id=it.user_id,
                roles=it.roles,
                valid_from=it.valid_from or today,
                valid_until=it.valid_until,
            )
            out.append(await repo_.insert(model, session=session))
            continue
        want = {"roles": it.roles, "valid_until": it.valid_until}
        if it.valid_from:
            want["valid_from"] = it.valid_from
        changed = {k: v for k, v in want.items() if doc.get(k) != v}
        out.append(
            await repo_.patch(doc["id"], changed, expected_version=doc["version"], session=session)
            if changed
            else doc
        )
    return out


# --- status setup ---------------------------------------------------------------------------------


class SetupStatus(BaseModel):
    model_config = _STRICT
    has_scope: bool
    has_operator_term: bool
    has_book: bool
    has_go_live_period: bool
    has_escalation_contact: bool
    missing: list[str]
    can_activate: bool


async def setup_status(ctx: repo.Ctx, estate_id: str) -> SetupStatus:
    est = await queries.get_estate(ctx, estate_id)
    if est is None:
        raise errors.NotFound("Kawasan tidak ditemukan.")
    gaps = await queries.activation_gaps(ctx, est)
    ectx = _at(ctx, estate_id)
    return SetupStatus(
        has_scope=await repo.scoped(SCOPES, ectx).count({"status": "active"}) > 0,
        has_operator_term=queries.GAP_TERM not in gaps,
        has_book=queries.GAP_BOOK not in gaps,
        has_go_live_period=queries.GAP_GO_LIVE not in gaps,
        has_escalation_contact=queries.GAP_CONTACT not in gaps,
        missing=gaps,
        can_activate=not gaps,
    )
