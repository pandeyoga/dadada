"""Model dan spec koleksi B: orang, kepemilikan, rumah tangga, anggota, perangkat (Task 6).

Kartu desain: `backend/estate/identity/design_card.md`. Penulisnya (service) menyusul di Task 7-12.
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal

from platform_data.schema import ActorRef, CollectionSpec, IndexSpec, register
from pydantic import AfterValidator, BaseModel, ConfigDict, Field, model_validator

from estate.identity.roles import Permission

_STRICT = ConfigDict(extra="forbid", strict=True)
_DATE = r"^\d{4}-(0[1-9]|1[0-2])-(0[1-9]|[12]\d|3[01])$"
_PERIOD = r"^\d{4}-(0[1-9]|1[0-2])$"
_E164 = r"^\+[1-9][0-9]{7,14}$"
_CARD = "backend/estate/identity/design_card.md"
_STR = {"$type": "string"}

# --- orang -----------------------------------------------------------------------------------


class Person(BaseModel):
    model_config = _STRICT
    full_name: str = Field(min_length=1, max_length=120)
    phone_e164: str | None = Field(None, pattern=_E164)
    email: str | None = Field(None, max_length=254)
    is_minor: bool = False
    birth_year: int | None = Field(None, ge=1900, le=2100)
    guardian_person_ids: list[str] = Field(default_factory=list, max_length=4)
    customer_id: str | None = Field(None, min_length=1)
    portal_user_id: str | None = Field(None, min_length=1)
    deceased_at: datetime | None = None
    merged_into: str | None = Field(None, min_length=1)

    @model_validator(mode="after")
    def _minor_has_guardian(self) -> Person:
        if self.is_minor and not self.guardian_person_ids:
            raise ValueError("anak di bawah umur wajib punya wali (guardian_person_ids)")
        return self


PERSONS = register(
    CollectionSpec(
        name="persons",
        model=Person,
        owner="estate.identity.household_service",
        patchable=frozenset({"portal_user_id", "customer_id"}),
        indexes=(
            IndexSpec(
                "uq_persons_phone",
                (("org_id", 1), ("phone_e164", 1)),
                unique=True,
                business_key=True,
                partial={"phone_e164": _STR},
            ),
            IndexSpec(
                "uq_persons_customer",
                (("org_id", 1), ("customer_id", 1)),
                unique=True,
                partial={"customer_id": _STR},
            ),
        ),
        design_card=_CARD,
        legacy_refs={"customer": "customer_id"},
    )
)

# --- kepemilikan -----------------------------------------------------------------------------


class OwnershipParty(BaseModel):
    model_config = _STRICT
    person_id: str = Field(min_length=1)
    role: Literal["owner", "co_owner"]
    share_bp: int | None = Field(None, ge=0, le=10000)


class UnitOwnership(BaseModel):
    model_config = _STRICT
    unit_id: str = Field(min_length=1)
    basis: Literal["bast_developer", "ajb_resale", "waris", "hibah", "lelang", "koreksi"]
    handover_id: str | None = Field(None, min_length=1)
    deal_id: str | None = Field(None, min_length=1)
    parties: list[OwnershipParty] = Field(min_length=1, max_length=10)
    valid_from: str = Field(pattern=_DATE)
    valid_to: str | None = Field(None, pattern=_DATE)
    status: Literal["pending_verification", "active", "ended", "disputed"]
    evidence_file_ids: list[str] = Field(default_factory=list, max_length=20)
    verified_by_user_id: str | None = Field(None, min_length=1)


OWNERSHIPS = register(
    CollectionSpec(
        name="unit_ownerships",
        model=UnitOwnership,
        owner="estate.identity.household_service",
        status_field="status",
        transitions={
            "pending_verification": frozenset({"active"}),
            "active": frozenset({"ended", "disputed"}),
            "disputed": frozenset({"active"}),
        },
        initial_states=frozenset({"pending_verification", "active"}),
        estate_scoped=True,
        indexes=(
            IndexSpec(
                "uq_ownership_unit_open",
                (("org_id", 1), ("unit_id", 1)),
                unique=True,
                partial={"status": {"$in": ["active", "disputed"]}},
            ),
            IndexSpec(
                "uq_ownership_handover",
                (("org_id", 1), ("handover_id", 1)),
                unique=True,
                business_key=True,
                partial={"handover_id": _STR},
            ),
        ),
        design_card=_CARD,
        legacy_refs={"unit": "unit_id", "handover": "handover_id"},
    )
)

# --- rumah tangga ----------------------------------------------------------------------------


class BillTo(BaseModel):
    model_config = _STRICT
    type: Literal["owner", "tenant"]
    person_id: str = Field(min_length=1)
    name_snapshot: str = Field(min_length=1, max_length=120)


class Onboarding(BaseModel):
    model_config = _STRICT
    source: Literal["bast_live", "bast_backfill", "manual"]
    invite_batch_id: str | None = Field(None, min_length=1)


class EmergencyContact(BaseModel):
    model_config = _STRICT
    name: str = Field(min_length=1, max_length=80)
    phone_e164: str = Field(pattern=_E164)
    relation: str = Field(min_length=1, max_length=40)


class Household(BaseModel):
    model_config = _STRICT
    unit_id: str = Field(min_length=1)
    unit_code: str = Field(min_length=1)
    ownership_id: str = Field(min_length=1)
    status: Literal["pending_activation", "active", "suspended", "ended"]
    occupancy: Literal["owner_occupied", "rented", "vacant", "unknown"]
    bill_to: BillTo
    ipl_start_period: str = Field(pattern=_PERIOD)
    onboarding: Onboarding
    emergency_contacts: list[EmergencyContact] = Field(default_factory=list, max_length=10)
    started_on: str = Field(pattern=_DATE)
    ended_on: str | None = Field(None, pattern=_DATE)
    status_reason: str | None = Field(None, max_length=200)
    status_event_id: str | None = Field(None, min_length=1)


HOUSEHOLDS = register(
    CollectionSpec(
        name="households",
        model=Household,
        owner="estate.identity.household_service",
        status_field="status",
        transitions={
            "pending_activation": frozenset({"active", "suspended", "ended"}),
            "active": frozenset({"suspended", "ended"}),
            "suspended": frozenset({"active", "ended"}),
        },
        initial_states=frozenset({"pending_activation"}),
        patchable=frozenset({"ownership_id", "occupancy", "emergency_contacts", "onboarding"}),
        estate_scoped=True,
        indexes=(
            IndexSpec(
                "uq_households_unit_open",
                (("org_id", 1), ("unit_id", 1)),
                unique=True,
                business_key=True,
                partial={"status": {"$in": ["pending_activation", "active", "suspended"]}},
            ),
            IndexSpec("ix_households_estate_status", (("org_id", 1), ("estate_id", 1), ("status", 1))),
        ),
        design_card=_CARD,
        legacy_refs={"unit": "unit_id"},
    )
)

# --- batch undangan --------------------------------------------------------------------------


class InviteBatch(BaseModel):
    model_config = _STRICT
    household_ids: list[str] = Field(min_length=1, max_length=500)
    requested_by: ActorRef
    status: Literal["draft", "sending", "sent"]
    sent_count: int = Field(0, ge=0)


INVITE_BATCHES = register(
    CollectionSpec(
        name="invite_batches",
        model=InviteBatch,
        owner="estate.identity.household_service",
        status_field="status",
        transitions={"draft": frozenset({"sending"}), "sending": frozenset({"sent"})},
        initial_states=frozenset({"draft"}),
        estate_scoped=True,
        indexes=(
            IndexSpec("uq_invite_batches_id", (("org_id", 1), ("id", 1)), unique=True, business_key=True),
            IndexSpec("ix_invite_batches_status", (("org_id", 1), ("estate_id", 1), ("status", 1))),
        ),
        design_card=_CARD,
    )
)

# --- anggota ---------------------------------------------------------------------------------

MemberRole = Literal["owner", "co_owner", "adult_member", "minor", "tenant_lead", "tenant_member", "helper"]


def _no_duplicates(v: list[str]) -> list[str]:
    if len(set(v)) != len(v):
        raise ValueError("permissions tidak boleh ganda")
    return v


# Validasi tingkat field (bukan model): berlaku juga untuk `repo.patch` dan `$jsonSchema` (enum).
_Permissions = Annotated[list[Permission], AfterValidator(_no_duplicates)]


class Invite(BaseModel):
    model_config = _STRICT
    status: Literal["pending", "accepted", "expired", "revoked"]
    # Nama yang diketik pengundang (pemilik: nama tagihan). Ditampilkan ke warga selama undangan belum
    # diterima, bukan `persons.full_name`, agar undangan tidak menjadi pencarian nomor -> nama (T11-b).
    name: str = Field(min_length=1, max_length=80)
    expires_at: datetime
    invited_by: ActorRef
    invited_by_member_id: str | None = Field(None, min_length=1)
    accepted_at: datetime | None = None


class HouseholdMember(BaseModel):
    model_config = _STRICT
    household_id: str = Field(min_length=1)
    unit_id: str = Field(min_length=1)
    person_id: str = Field(min_length=1)
    role: MemberRole
    resides: bool
    permissions: _Permissions = Field(default_factory=list, max_length=5)
    valid_from: str | None = Field(None, pattern=_DATE)
    valid_until: str | None = Field(None, pattern=_DATE)
    lease_ref: str | None = Field(None, max_length=120)
    invite: Invite | None = None
    status: Literal["invited", "active", "revoked", "expired"]
    revoked_at: datetime | None = None
    revoked_by: ActorRef | None = None
    revoked_reason: str | None = Field(None, max_length=200)
    purge_after: datetime | None = None


MEMBERS = register(
    CollectionSpec(
        name="household_members",
        model=HouseholdMember,
        owner="estate.identity.member_service",
        status_field="status",
        transitions={
            "invited": frozenset({"active", "expired", "revoked"}),
            "active": frozenset({"revoked", "expired"}),
        },
        initial_states=frozenset({"invited"}),
        patchable=frozenset(
            {
                "permissions",
                "valid_until",
                "valid_from",
                "invite",
                "revoked_reason",
                "purge_after",
                "revoked_at",
                "revoked_by",
            }
        ),
        estate_scoped=True,
        retention="penyewa/ART dicabut atau kedaluwarsa: purge_after +1 tahun (TTL)",
        indexes=(
            IndexSpec(
                "uq_members_open",
                (("org_id", 1), ("household_id", 1), ("person_id", 1)),
                unique=True,
                business_key=True,
                partial={"status": {"$in": ["invited", "active"]}},
            ),
            IndexSpec("ix_members_person", (("org_id", 1), ("person_id", 1), ("status", 1))),
            IndexSpec("ttl_members_purge", (("purge_after", 1),), ttl_seconds=0),
        ),
        design_card=_CARD,
    )
)

# --- masa hunian -----------------------------------------------------------------------------


class OccupancyPeriod(BaseModel):
    model_config = _STRICT
    household_id: str = Field(min_length=1)
    unit_id: str = Field(min_length=1)
    occupant_type: Literal["owner", "tenant"]
    starts_on: str = Field(pattern=_DATE)
    ends_on: str | None = Field(None, pattern=_DATE)
    status: Literal["open", "closed"]


OCCUPANCY = register(
    CollectionSpec(
        name="occupancy_periods",
        model=OccupancyPeriod,
        owner="estate.identity.household_service",
        status_field="status",
        transitions={"open": frozenset({"closed"})},
        initial_states=frozenset({"open"}),
        estate_scoped=True,
        indexes=(
            IndexSpec(
                "uq_occupancy_open",
                (("org_id", 1), ("unit_id", 1)),
                unique=True,
                business_key=True,
                partial={"status": "open"},
            ),
        ),
        design_card=_CARD,
    )
)

# --- persetujuan (append-only) ---------------------------------------------------------------


class ConsentEvidence(BaseModel):
    model_config = _STRICT
    ip_hash: str | None = None
    device_id: str | None = None
    file_id: str | None = None


class ConsentRecord(BaseModel):
    model_config = _STRICT
    person_id: str = Field(min_length=1)
    given_by_person_id: str = Field(min_length=1)
    purpose: Literal["pdp_resident_app", "guardian_minor"]
    text_version: str = Field(min_length=1, max_length=40)
    action: Literal["given", "withdrawn"]
    channel: Literal["app", "staff"]
    evidence: ConsentEvidence = Field(default_factory=ConsentEvidence)
    at: datetime


CONSENTS = register(
    CollectionSpec(
        name="consent_records",
        model=ConsentRecord,
        owner="estate.identity.member_service",
        indexes=(
            IndexSpec(
                "uq_consent_event",
                (("org_id", 1), ("person_id", 1), ("purpose", 1), ("at", 1)),
                unique=True,
                business_key=True,
            ),
        ),
        design_card=_CARD,
    )
)

# --- perangkat -------------------------------------------------------------------------------


class AppDevice(BaseModel):
    model_config = _STRICT
    portal_user_id: str = Field(min_length=1)
    device_id: str = Field(pattern=r"^[A-Za-z0-9_-]{8,64}$")
    platform: Literal["web", "android", "ios"]
    name: str = Field(max_length=60)
    refresh_hash: str = Field(min_length=1)
    refresh_family: str = Field(min_length=1)
    refresh_rotated_at: datetime
    step_up_at: datetime | None = None
    step_up_method: Literal["otp", "staff_code"] | None = None
    step_up_ref: str | None = Field(None, min_length=1)
    last_seen_at: datetime
    idle_expires_at: datetime
    status: Literal["active", "revoked"]
    revoked_at: datetime | None = None
    revoked_by: Literal["self", "owner", "manager", "refresh_reuse", "logout"] | None = None


DEVICES = register(
    CollectionSpec(
        name="app_devices",
        model=AppDevice,
        owner="estate.identity.auth_service",
        status_field="status",
        transitions={"active": frozenset({"revoked"})},
        initial_states=frozenset({"active"}),
        patchable=frozenset(
            {
                "refresh_hash",
                "refresh_family",
                "refresh_rotated_at",
                "step_up_at",
                "step_up_method",
                "step_up_ref",
                "last_seen_at",
                "idle_expires_at",
                "name",
            }
        ),
        indexes=(
            IndexSpec(
                "uq_devices_user_device",
                (("org_id", 1), ("portal_user_id", 1), ("device_id", 1)),
                unique=True,
                business_key=True,
                partial={"status": "active"},
            ),
            IndexSpec("uq_devices_refresh", (("refresh_hash", 1),), unique=True, global_scope=True),
        ),
        design_card=_CARD,
    )
)

# --- tautan tertunda (R18: tanpa scope kawasan) ----------------------------------------------


class PendingLink(BaseModel):
    model_config = _STRICT
    handover_id: str = Field(min_length=1)
    unit_id: str = Field(min_length=1)
    project_id: str = Field(min_length=1)
    cluster_id: str | None = Field(None, min_length=1)
    reason: Literal["no_scope", "no_party_phone", "conflict"]
    detail: str | None = Field(None, max_length=200)
    status: Literal["open", "resolved"]


PENDING_LINKS = register(
    CollectionSpec(
        name="estate_pending_links",
        model=PendingLink,
        owner="estate.identity.household_service",
        status_field="status",
        transitions={"open": frozenset({"resolved"})},
        initial_states=frozenset({"open"}),
        # Evaluasi ulang tautan yang tetap `open` menaikkan `version` -> kunci relink R20 baru.
        patchable=frozenset({"reason", "detail"}),
        indexes=(
            IndexSpec(
                "uq_pending_handover", (("org_id", 1), ("handover_id", 1)), unique=True, business_key=True
            ),
            IndexSpec("ix_pending_project_status", (("org_id", 1), ("project_id", 1), ("status", 1))),
        ),
        design_card=_CARD,
    )
)
