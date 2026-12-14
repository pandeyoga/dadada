"""Model dan spec koleksi `estates`. Kartu desain: `backend/estate/identity/design_card.md`."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from platform_data.schema import CollectionSpec, IndexSpec, register
from pydantic import BaseModel, ConfigDict, Field, field_validator

_STRICT = ConfigDict(extra="forbid", strict=True)


class EscalationContact(BaseModel):
    model_config = _STRICT
    id: str = Field(min_length=1)
    name: str = Field(min_length=1, max_length=80)
    phone_e164: str = Field(pattern=r"^\+62[0-9]{8,13}$")
    kind: Literal["on_call_manager", "estate_emergency"]
    user_id: str | None = None
    order: int = Field(ge=0, le=99)


class EstateSettings(BaseModel):
    model_config = _STRICT
    due_day: int = Field(10, ge=1, le=28)


class Estate(BaseModel):
    model_config = _STRICT
    project_id: str = Field(min_length=1)
    code: str = Field(pattern=r"^[A-Z0-9-]{2,16}$")
    name: str = Field(min_length=1, max_length=120)
    kind: Literal["perumahan", "apartemen", "campuran"]
    timezone: Literal["Asia/Jakarta", "Asia/Makassar", "Asia/Jayapura"] = "Asia/Jakarta"
    status: Literal["setup", "active", "archived"] = "setup"
    go_live_period: str | None = Field(None, pattern=r"^\d{4}-(0[1-9]|1[0-2])$")
    escalation_contacts: list[EscalationContact] = Field(default_factory=list, max_length=10)
    settings: EstateSettings = Field(default_factory=EstateSettings)


ESTATES = register(
    CollectionSpec(
        name="estates",
        model=Estate,
        owner="estate.identity.service",
        status_field="status",
        transitions={"setup": frozenset({"active"}), "active": frozenset({"archived"})},
        initial_states=frozenset({"setup"}),
        patchable=frozenset(
            {"name", "kind", "timezone", "go_live_period", "escalation_contacts", "settings"}
        ),
        indexes=(
            IndexSpec("uq_estates_code", (("org_id", 1), ("code", 1)), unique=True, business_key=True),
            IndexSpec("uq_estates_project", (("org_id", 1), ("project_id", 1)), unique=True),
        ),
        design_card="backend/estate/identity/design_card.md",
        legacy_refs={"project": "project_id"},
    )
)


class EstatePatch(BaseModel):
    """Isi `patch_estate`: hanya field yang dikirim ditulis (`model_fields_set`).

    `None` berarti "kosongkan" hanya untuk `go_live_period`; untuk field lain `None` ditolak penulis."""

    model_config = _STRICT
    name: str | None = Field(None, min_length=1, max_length=120)
    kind: Literal["perumahan", "apartemen", "campuran"] | None = None
    timezone: Literal["Asia/Jakarta", "Asia/Makassar", "Asia/Jayapura"] | None = None
    go_live_period: str | None = Field(None, pattern=r"^\d{4}-(0[1-9]|1[0-2])$")
    escalation_contacts: list[EscalationContact] | None = Field(None, max_length=10)
    settings: EstateSettings | None = None


# --- cakupan kawasan (DD-33) ---------------------------------------------------------------------


class EstateScope(BaseModel):
    model_config = _STRICT
    project_id: str = Field(min_length=1)
    cluster_id: str | None = Field(None, min_length=1)
    cluster_key: str = Field(min_length=1)  # `cluster_id` atau "*" (proyek utuh)
    status: Literal["active", "ended"] = "active"
    valid_from: datetime
    valid_to: datetime | None = None


class ScopeLock(BaseModel):
    model_config = _STRICT
    project_id: str = Field(min_length=1)
    touched_at: datetime


SCOPES = register(
    CollectionSpec(
        name="estate_scopes",
        model=EstateScope,
        owner="estate.identity.setup_service",
        status_field="status",
        transitions={"active": frozenset({"ended"})},
        initial_states=frozenset({"active"}),
        estate_scoped=True,
        indexes=(
            IndexSpec(
                "uq_scopes_active",
                (("org_id", 1), ("project_id", 1), ("cluster_key", 1)),
                unique=True,
                business_key=True,
                partial={"status": "active"},
            ),
            IndexSpec("ix_scopes_estate", (("org_id", 1), ("estate_id", 1), ("status", 1))),
        ),
        design_card="backend/estate/identity/design_card.md",
        legacy_refs={"project": "project_id"},
    )
)

SCOPE_LOCKS = register(
    CollectionSpec(
        name="estate_scope_locks",
        model=ScopeLock,
        owner="estate.identity.setup_service",
        patchable=frozenset({"touched_at"}),
        indexes=(
            IndexSpec(
                "uq_scope_locks_project", (("org_id", 1), ("project_id", 1)), unique=True, business_key=True
            ),
        ),
        design_card="backend/estate/identity/design_card.md",
    )
)

# --- operator -------------------------------------------------------------------------------------

_DATE = r"^\d{4}-(0[1-9]|1[0-2])-(0[1-9]|[12]\d|3[01])$"
_PERIOD = r"^\d{4}-(0[1-9]|1[0-2])$"


class TaxProfile(BaseModel):
    model_config = _STRICT
    is_pkp: bool
    pkp_since: str | None = Field(None, pattern=_DATE)
    npwp_masked: str | None = None
    npwp_enc: str | None = None


class BankAccount(BaseModel):
    model_config = _STRICT
    id: str = Field(min_length=1)
    bank_code: str = Field(min_length=2, max_length=12)
    number_masked: str = Field(min_length=1)
    number_enc: str = Field(min_length=1)
    holder_name: str = Field(min_length=1, max_length=120)
    purpose: Literal["collection", "refund_payout", "expense"]


class EstateOperator(BaseModel):
    model_config = _STRICT
    kind: Literal["developer", "badan_pengelola", "ppprs", "paguyuban", "vendor"]
    legal_name: str = Field(min_length=1, max_length=160)
    tax_profile: TaxProfile
    bank_accounts: list[BankAccount] = Field(default_factory=list, max_length=10)


OPERATORS = register(
    CollectionSpec(
        name="estate_operators",
        model=EstateOperator,
        owner="estate.identity.setup_service",
        patchable=frozenset({"tax_profile", "bank_accounts"}),
        indexes=(
            IndexSpec(
                "uq_operators_legal_name",
                (("org_id", 1), ("legal_name", 1)),
                unique=True,
                business_key=True,
            ),
            IndexSpec("ix_operators_kind", (("org_id", 1), ("kind", 1))),
        ),
        design_card="backend/estate/identity/design_card.md",
    )
)

# --- buku dan ketentuan operator -----------------------------------------------------------------


class TaxSettings(BaseModel):
    model_config = _STRICT
    is_pkp: bool
    price_includes_ppn: bool
    ppn_rate_bp: int = Field(ge=0, le=10000)
    dpp_method: Literal["nilai_lain_11_12", "harga_jual"]
    effective_from: str = Field(pattern=_PERIOD)


class LedgerBook(BaseModel):
    model_config = _STRICT
    operator_id: str = Field(min_length=1)
    code: str = Field(pattern=r"^[A-Z0-9-]{2,24}$")
    currency: Literal["IDR"] = "IDR"
    period_locked_until: str | None = Field(None, pattern=_PERIOD)
    tax_settings: TaxSettings
    status: Literal["active", "closed"] = "active"


BOOKS = register(
    CollectionSpec(
        name="ledger_books",
        model=LedgerBook,
        owner="estate.identity.setup_service",
        status_field="status",
        transitions={"active": frozenset({"closed"})},
        initial_states=frozenset({"active"}),
        estate_scoped=True,
        indexes=(IndexSpec("uq_books_code", (("org_id", 1), ("code", 1)), unique=True, business_key=True),),
        design_card="backend/estate/identity/design_card.md",
    )
)


class BasisDoc(BaseModel):
    model_config = _STRICT
    type: str = Field(min_length=1, max_length=40)
    ref: str = Field(min_length=1, max_length=120)
    file_id: str | None = None


class OperatorTerm(BaseModel):
    model_config = _STRICT
    operator_id: str = Field(min_length=1)
    book_id: str = Field(min_length=1)
    valid_from: str = Field(pattern=_DATE)
    valid_to: str | None = Field(None, pattern=_DATE)
    scope_services: list[str] = Field(default_factory=list, max_length=20)
    basis_doc: BasisDoc
    status: Literal["active", "ended"] = "active"


TERMS = register(
    CollectionSpec(
        name="operator_terms",
        model=OperatorTerm,
        owner="estate.identity.setup_service",
        status_field="status",
        transitions={"active": frozenset({"ended"})},
        initial_states=frozenset({"active"}),
        estate_scoped=True,
        indexes=(
            IndexSpec(
                "uq_terms_active",
                (("org_id", 1), ("estate_id", 1)),
                unique=True,
                business_key=True,
                partial={"status": "active"},
            ),
        ),
        design_card="backend/estate/identity/design_card.md",
    )
)

# --- penugasan staf -------------------------------------------------------------------------------

StaffRole = Literal["satpam", "pengelola_admin", "pengelola_finance", "teknisi_kawasan"]


class StaffAssignment(BaseModel):
    model_config = _STRICT
    user_id: str = Field(min_length=1)
    roles: list[StaffRole] = Field(min_length=1, max_length=4)
    valid_from: str = Field(pattern=_DATE)
    valid_until: str | None = Field(None, pattern=_DATE)
    status: Literal["active", "ended"] = "active"

    @field_validator("roles")
    @classmethod
    def _unique(cls, v: list[str]) -> list[str]:
        if len(set(v)) != len(v):
            raise ValueError("roles tidak boleh ganda")
        return v


STAFF = register(
    CollectionSpec(
        name="estate_staff_assignments",
        model=StaffAssignment,
        owner="estate.identity.setup_service",
        status_field="status",
        transitions={"active": frozenset({"ended"})},
        initial_states=frozenset({"active"}),
        estate_scoped=True,
        patchable=frozenset({"roles", "valid_from", "valid_until"}),
        indexes=(
            IndexSpec(
                "uq_staff_active",
                (("org_id", 1), ("estate_id", 1), ("user_id", 1)),
                unique=True,
                business_key=True,
                partial={"status": "active"},
            ),
            IndexSpec("ix_staff_user", (("org_id", 1), ("user_id", 1), ("status", 1))),
        ),
        design_card="backend/estate/identity/design_card.md",
    )
)
