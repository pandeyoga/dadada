"""Rute setup kawasan pengelola: kawasan, cakupan, operator, rekening, buku, ketentuan, staf, aktivasi."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any, Generic, Literal, TypeVar

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from platform_data import idempotency
from pydantic import BaseModel, ConfigDict, Field

from estate.adapters import staff_auth
from estate.api.deps import (
    IdemRequest,
    ctx_of,
    gate,
    owned_estate,
    owned_operator,
    require_idempotency,
    require_org_owner,
)
from estate.api.manager_v1 import EstateOut
from estate.identity import queries, service, setup_service
from estate.identity.models import (
    EscalationContact,
    Estate,
    EstatePatch,
    EstateSettings,
    TaxSettings,
)
from estate.identity.setup_service import (
    AssignmentIn,
    BankAccountIn,
    OperatorIn,
    SetupStatus,
    TermIn,
)

router = APIRouter(prefix="/api/manager/v1", tags=["estate-manager-setup"])

_STRICT = ConfigDict(extra="forbid", strict=True)
_T = TypeVar("_T")
_NONE = {"x-authz": "org_owner", "x-money": False, "x-scope": "none"}
_ORG = {"x-authz": "org_owner", "x-money": False, "x-scope": "org"}
_ESTATE = {"x-authz": "org_owner", "x-money": False, "x-scope": "estate"}
_READ = Depends(gate(write=False))
_WRITE = Depends(gate(write=True))

# --- DTO keluar: hanya field publik (tanpa `_id`, `*_enc`, `*_hash`, `*_hmac`) -----------------------


class Items(BaseModel, Generic[_T]):
    model_config = _STRICT
    items: list[_T]


class ScopeOut(BaseModel):
    model_config = _STRICT
    id: str
    project_id: str
    cluster_id: str | None
    status: str
    valid_from: str
    valid_to: str | None
    version: int


class TaxProfileOut(BaseModel):
    model_config = _STRICT
    is_pkp: bool
    pkp_since: str | None
    npwp_masked: str | None


class BankAccountOut(BaseModel):
    model_config = _STRICT
    id: str
    bank_code: str
    number_masked: str
    holder_name: str
    purpose: str


class OperatorOut(BaseModel):
    model_config = _STRICT
    id: str
    kind: str
    legal_name: str
    tax_profile: TaxProfileOut
    bank_accounts: list[BankAccountOut]
    version: int


class BookOut(BaseModel):
    model_config = _STRICT
    id: str
    operator_id: str
    code: str
    currency: str
    period_locked_until: str | None
    tax_settings: TaxSettings
    status: str
    version: int


class TermOut(BaseModel):
    model_config = _STRICT
    id: str
    operator_id: str
    book_id: str
    valid_from: str
    valid_to: str | None
    scope_services: list[str]
    status: str
    version: int


class StaffOut(BaseModel):
    model_config = _STRICT
    id: str
    user_id: str
    roles: list[str]
    valid_from: str
    valid_until: str | None
    status: str
    version: int


class SetupStatusOut(SetupStatus):
    pass


def _pick(model: type[BaseModel], doc: dict[str, Any]) -> dict[str, Any]:
    return {k: doc[k] for k in model.model_fields if k in doc}


def _estate(doc: dict) -> dict:
    return EstateOut(**_pick(EstateOut, doc)).model_dump(mode="json")


def _scope(doc: dict) -> dict:
    d = _pick(ScopeOut, doc)
    d["valid_from"] = doc["valid_from"].isoformat()
    d["valid_to"] = doc["valid_to"].isoformat() if doc.get("valid_to") else None
    return ScopeOut(**d).model_dump(mode="json")


def _operator(doc: dict) -> dict:
    d = _pick(OperatorOut, doc)
    d["tax_profile"] = TaxProfileOut(**_pick(TaxProfileOut, doc["tax_profile"]))
    d["bank_accounts"] = [BankAccountOut(**_pick(BankAccountOut, b)) for b in doc["bank_accounts"]]
    return OperatorOut(**d).model_dump(mode="json")


def _plain(model: type[BaseModel]) -> Callable[[dict], dict]:
    return lambda doc: model(**_pick(model, doc)).model_dump(mode="json")


_book, _term, _staff = _plain(BookOut), _plain(TermOut), _plain(StaffOut)

# --- DTO masuk --------------------------------------------------------------------------------------


class EstateIn(BaseModel):
    """Model `Estate` tanpa `status` (kawasan baru selalu `setup`)."""

    model_config = _STRICT
    project_id: str = Field(min_length=1)
    code: str = Field(pattern=r"^[A-Z0-9-]{2,16}$")
    name: str = Field(min_length=1, max_length=120)
    kind: Literal["perumahan", "apartemen", "campuran"]
    timezone: Literal["Asia/Jakarta", "Asia/Makassar", "Asia/Jayapura"] = "Asia/Jakarta"
    go_live_period: str | None = Field(None, pattern=r"^\d{4}-(0[1-9]|1[0-2])$")
    escalation_contacts: list[EscalationContact] = Field(default_factory=list, max_length=10)
    settings: EstateSettings = Field(default_factory=EstateSettings)


class EstatePatchIn(EstatePatch):
    version: int = Field(ge=1)


class VersionIn(BaseModel):
    model_config = _STRICT
    version: int = Field(ge=1)


class ScopeIn(BaseModel):
    model_config = _STRICT
    cluster_id: str | None = Field(None, min_length=1)


class BankAccountPostIn(BankAccountIn):
    version: int = Field(ge=1)


class BookIn(BaseModel):
    model_config = _STRICT
    operator_id: str = Field(min_length=1)
    code: str = Field(min_length=1, max_length=24)
    tax_settings: TaxSettings | None = None


class StaffPutIn(BaseModel):
    model_config = _STRICT
    assignments: list[AssignmentIn] = Field(max_length=200)


# --- pembantu tulis ---------------------------------------------------------------------------------


_IDEM_ESTATES_CREATE = Depends(require_idempotency("manager.v1.estates.create"))
_IDEM_ESTATES_PATCH = Depends(require_idempotency("manager.v1.estates.patch"))
_IDEM_ESTATES_ACTIVATE = Depends(require_idempotency("manager.v1.estates.activate"))
_IDEM_SCOPES_CREATE = Depends(require_idempotency("manager.v1.scopes.create"))
_IDEM_SCOPES_END = Depends(require_idempotency("manager.v1.scopes.end"))
_IDEM_OPERATORS_CREATE = Depends(require_idempotency("manager.v1.operators.create"))
_IDEM_OPERATORS_BANK_ACCOUNTS_ADD = Depends(require_idempotency("manager.v1.operators.bank-accounts.add"))
_IDEM_BOOKS_CREATE = Depends(require_idempotency("manager.v1.books.create"))
_IDEM_TERMS_CREATE = Depends(require_idempotency("manager.v1.terms.create"))
_IDEM_STAFF_PUT = Depends(require_idempotency("manager.v1.staff.put"))


async def _write(
    idem: IdemRequest,
    user: staff_auth.StaffUser,
    fn: Callable[[Any], Awaitable[tuple[int, dict]]],
    *,
    action: str,
    resource: str,
) -> JSONResponse:
    """Tulis idempoten dalam satu transaksi; audit legacy sesudah commit dan tidak pernah menggagalkan."""
    status, body, replayed = await idempotency.execute(
        org_id=idem.org_id,
        actor_key=idem.actor_key,
        route=idem.route,
        key=idem.key,
        body_hash=idem.body_hash,
        fn=fn,
    )
    if not replayed:
        entity = body.get("id") if isinstance(body, dict) else None
        await staff_auth.audit_safe(user, action, resource, entity)
    return JSONResponse(status_code=status, content=body)


# --- kawasan ---------------------------------------------------------------------------------------


@router.get("/estates", response_model=Items[EstateOut], openapi_extra=_NONE)
async def list_estates(
    user: staff_auth.StaffUser = Depends(require_org_owner), _g: staff_auth.StaffUser = _READ
) -> dict:
    return {"items": [_estate(d) for d in await queries.list_estates(ctx_of(user))]}


@router.post("/estates", response_model=EstateOut, status_code=201, openapi_extra=_NONE)
async def create_estate(
    body: EstateIn,
    user: staff_auth.StaffUser = Depends(require_org_owner),
    _g: staff_auth.StaffUser = _WRITE,
    idem: IdemRequest = _IDEM_ESTATES_CREATE,
) -> JSONResponse:
    async def fn(session: Any) -> tuple[int, dict]:
        doc = await service.create_estate(ctx_of(user), Estate(**body.model_dump()), session=session)
        return 201, _estate(doc)

    return await _write(idem, user, fn, action="estate_create", resource="estate")


@router.patch("/estates/{eid}", response_model=EstateOut, openapi_extra=_ESTATE)
async def patch_estate(
    eid: str,
    body: EstatePatchIn,
    user: staff_auth.StaffUser = Depends(owned_estate),
    _g: staff_auth.StaffUser = _WRITE,
    idem: IdemRequest = _IDEM_ESTATES_PATCH,
) -> JSONResponse:
    sent = {k: getattr(body, k) for k in body.model_fields_set if k != "version"}

    async def fn(session: Any) -> tuple[int, dict]:
        doc = await service.patch_estate(
            ctx_of(user), eid, EstatePatch(**sent), body.version, session=session
        )
        return 200, _estate(doc)

    return await _write(idem, user, fn, action="estate_patch", resource="estate")


@router.post("/estates/{eid}/activate", response_model=EstateOut, openapi_extra=_ESTATE)
async def activate_estate(
    eid: str,
    body: VersionIn,
    user: staff_auth.StaffUser = Depends(owned_estate),
    _g: staff_auth.StaffUser = _WRITE,
    idem: IdemRequest = _IDEM_ESTATES_ACTIVATE,
) -> JSONResponse:
    async def fn(session: Any) -> tuple[int, dict]:
        return 200, _estate(await service.activate_estate(ctx_of(user), eid, body.version, session=session))

    return await _write(idem, user, fn, action="estate_activate", resource="estate")


@router.get("/estates/{eid}/setup-status", response_model=SetupStatusOut, openapi_extra=_ESTATE)
async def get_setup_status(
    eid: str, user: staff_auth.StaffUser = Depends(owned_estate), _g: staff_auth.StaffUser = _READ
) -> dict:
    return (await setup_service.setup_status(ctx_of(user), eid)).model_dump(mode="json")


# --- cakupan ---------------------------------------------------------------------------------------


@router.get("/estates/{eid}/scopes", response_model=Items[ScopeOut], openapi_extra=_ESTATE)
async def list_scopes(
    eid: str, user: staff_auth.StaffUser = Depends(owned_estate), _g: staff_auth.StaffUser = _READ
) -> dict:
    return {"items": [_scope(d) for d in await queries.list_scopes(ctx_of(user), eid)]}


@router.post("/estates/{eid}/scopes", response_model=ScopeOut, status_code=201, openapi_extra=_ESTATE)
async def create_scope(
    eid: str,
    body: ScopeIn,
    user: staff_auth.StaffUser = Depends(owned_estate),
    _g: staff_auth.StaffUser = _WRITE,
    idem: IdemRequest = _IDEM_SCOPES_CREATE,
) -> JSONResponse:
    async def fn(session: Any) -> tuple[int, dict]:
        doc = await setup_service.create_scope(ctx_of(user), eid, body.cluster_id, session=session)
        return 201, _scope(doc)

    return await _write(idem, user, fn, action="estate_scope_create", resource="estate_scope")


@router.post("/estates/{eid}/scopes/{sid}/end", response_model=ScopeOut, openapi_extra=_ESTATE)
async def end_scope(
    eid: str,
    sid: str,
    body: VersionIn,
    user: staff_auth.StaffUser = Depends(owned_estate),
    _g: staff_auth.StaffUser = _WRITE,
    idem: IdemRequest = _IDEM_SCOPES_END,
) -> JSONResponse:
    async def fn(session: Any) -> tuple[int, dict]:
        doc = await setup_service.end_scope(ctx_of(user), eid, sid, body.version, session=session)
        return 200, _scope(doc)

    return await _write(idem, user, fn, action="estate_scope_end", resource="estate_scope")


# --- operator dan rekening --------------------------------------------------------------------------


@router.get("/operators", response_model=Items[OperatorOut], openapi_extra=_NONE)
async def list_operators(
    user: staff_auth.StaffUser = Depends(require_org_owner), _g: staff_auth.StaffUser = _READ
) -> dict:
    return {"items": [_operator(d) for d in await queries.list_operators(ctx_of(user))]}


@router.post("/operators", response_model=OperatorOut, status_code=201, openapi_extra=_NONE)
async def create_operator(
    body: OperatorIn,
    user: staff_auth.StaffUser = Depends(require_org_owner),
    _g: staff_auth.StaffUser = _WRITE,
    idem: IdemRequest = _IDEM_OPERATORS_CREATE,
) -> JSONResponse:
    async def fn(session: Any) -> tuple[int, dict]:
        return 201, _operator(await setup_service.create_operator(ctx_of(user), body, session=session))

    return await _write(idem, user, fn, action="estate_operator_create", resource="estate_operator")


@router.post("/operators/{oid}/bank-accounts", response_model=OperatorOut, openapi_extra=_ORG)
async def add_bank_account(
    oid: str,
    body: BankAccountPostIn,
    user: staff_auth.StaffUser = Depends(owned_operator),
    _g: staff_auth.StaffUser = _WRITE,
    idem: IdemRequest = _IDEM_OPERATORS_BANK_ACCOUNTS_ADD,
) -> JSONResponse:
    async def fn(session: Any) -> tuple[int, dict]:
        doc = await setup_service.add_bank_account(ctx_of(user), oid, body, body.version, session=session)
        return 200, _operator(doc)

    return await _write(idem, user, fn, action="estate_bank_account_add", resource="estate_operator")


# --- buku, ketentuan, staf -------------------------------------------------------------------------


@router.get("/estates/{eid}/books", response_model=Items[BookOut], openapi_extra=_ESTATE)
async def list_books(
    eid: str, user: staff_auth.StaffUser = Depends(owned_estate), _g: staff_auth.StaffUser = _READ
) -> dict:
    return {"items": [_book(d) for d in await queries.list_books(ctx_of(user), eid)]}


@router.post("/estates/{eid}/books", response_model=BookOut, status_code=201, openapi_extra=_ESTATE)
async def create_book(
    eid: str,
    body: BookIn,
    user: staff_auth.StaffUser = Depends(owned_estate),
    _g: staff_auth.StaffUser = _WRITE,
    idem: IdemRequest = _IDEM_BOOKS_CREATE,
) -> JSONResponse:
    async def fn(session: Any) -> tuple[int, dict]:
        doc = await setup_service.create_book(
            ctx_of(user), eid, body.operator_id, body.code, body.tax_settings, session=session
        )
        return 201, _book(doc)

    return await _write(idem, user, fn, action="estate_book_create", resource="ledger_book")


@router.post("/estates/{eid}/terms", response_model=TermOut, status_code=201, openapi_extra=_ESTATE)
async def create_term(
    eid: str,
    body: TermIn,
    user: staff_auth.StaffUser = Depends(owned_estate),
    _g: staff_auth.StaffUser = _WRITE,
    idem: IdemRequest = _IDEM_TERMS_CREATE,
) -> JSONResponse:
    async def fn(session: Any) -> tuple[int, dict]:
        return 201, _term(await setup_service.create_term(ctx_of(user), eid, body, session=session))

    return await _write(idem, user, fn, action="estate_term_create", resource="operator_term")


@router.get("/estates/{eid}/staff", response_model=Items[StaffOut], openapi_extra=_ESTATE)
async def list_staff(
    eid: str, user: staff_auth.StaffUser = Depends(owned_estate), _g: staff_auth.StaffUser = _READ
) -> dict:
    return {"items": [_staff(d) for d in await queries.list_staff(ctx_of(user), eid)]}


@router.put("/estates/{eid}/staff", response_model=Items[StaffOut], openapi_extra=_ESTATE)
async def put_staff(
    eid: str,
    body: StaffPutIn,
    user: staff_auth.StaffUser = Depends(owned_estate),
    _g: staff_auth.StaffUser = _WRITE,
    idem: IdemRequest = _IDEM_STAFF_PUT,
) -> JSONResponse:
    async def fn(session: Any) -> tuple[int, dict]:
        rows = await setup_service.put_staff(ctx_of(user), eid, body.assignments, session=session)
        return 200, {"items": [_staff(d) for d in rows]}

    return await _write(idem, user, fn, action="estate_staff_put", resource="estate_staff")
