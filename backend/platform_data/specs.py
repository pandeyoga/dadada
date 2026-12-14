"""Sembilan koleksi platform `pd_*`. Kartu desain: `backend/platform_data/design_card.md`.

Semua spec `base_fields=False`: model menulis semua field sendiri. Field wajib kecuali yang `| None`.
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from platform_data.schema import ActorRef, CollectionSpec, IndexSpec, register

CARD = "backend/platform_data/design_card.md"
_STRICT = ConfigDict(extra="forbid", strict=True)

Ident = Annotated[str, Field(min_length=1)]
Detail = Annotated[str, Field(max_length=2000)]


def _uq(name: str, *keys: str, global_scope: bool = False) -> IndexSpec:
    return IndexSpec(
        name, tuple((k, 1) for k in keys), unique=True, business_key=True, global_scope=global_scope
    )


def _ix(name: str, *keys: str, global_scope: bool = False) -> IndexSpec:
    return IndexSpec(name, tuple((k, 1) for k in keys), global_scope=global_scope)


def _ttl(name: str, key: str, seconds: int) -> IndexSpec:
    return IndexSpec(name, ((key, 1),), ttl_seconds=seconds)


# --- pd_idempotency_keys ----------------------------------------------------------------------


class IdempotencyKey(BaseModel):
    model_config = _STRICT
    id: Ident
    org_id: Ident
    actor_key: str
    route: str
    key: str
    body_hash: str
    status: Literal["in_progress", "completed"]
    lease_until: datetime
    response_status: int | None = None
    response_body: dict[str, Any] | None = None
    created_at: datetime
    completed_at: datetime | None = None


IDEMPOTENCY_KEYS = register(
    CollectionSpec(
        name="pd_idempotency_keys",
        model=IdempotencyKey,
        owner="platform_data.idempotency",
        indexes=(
            _uq("uq_idem", "org_id", "actor_key", "route", "key"),
            _ttl("ttl_idem", "created_at", 86400),
        ),
        design_card=CARD,
        status_field="status",
        transitions={"in_progress": frozenset({"completed"})},
        initial_states=frozenset({"in_progress"}),
        base_fields=False,
        retention="ttl:86400s",
    )
)


# --- pd_outbox_events -------------------------------------------------------------------------


class AggregateRef(BaseModel):
    model_config = _STRICT
    type: str
    id: str


class OutboxEvent(BaseModel):
    model_config = _STRICT
    id: Ident
    org_id: Ident
    topic: str
    aggregate: AggregateRef
    payload: dict[str, Any]
    dedup_key: str
    status: Literal["pending", "done", "dead"]
    attempts: Annotated[int, Field(ge=0)]
    available_at: datetime
    lease_until: datetime | None = None
    last_error: Detail | None = None
    created_at: datetime
    updated_at: datetime
    done_at: datetime | None = None


OUTBOX_EVENTS = register(
    CollectionSpec(
        name="pd_outbox_events",
        model=OutboxEvent,
        owner="platform_data.outbox",
        indexes=(
            _uq("uq_outbox_dedup", "dedup_key", global_scope=True),
            _ix("ix_outbox_claim", "status", "available_at", global_scope=True),
            _ix("ix_outbox_org", "org_id", "status", "available_at"),
        ),
        design_card=CARD,
        status_field="status",
        transitions={"pending": frozenset({"done", "dead"}), "dead": frozenset({"pending"})},
        initial_states=frozenset({"pending"}),
        base_fields=False,
    )
)


# --- pd_event_consumptions --------------------------------------------------------------------


class EventConsumption(BaseModel):
    model_config = _STRICT
    id: Ident
    org_id: Ident
    event_id: str
    handler: str
    consumed_at: datetime


EVENT_CONSUMPTIONS = register(
    CollectionSpec(
        name="pd_event_consumptions",
        model=EventConsumption,
        owner="platform_data.outbox",
        indexes=(_uq("uq_consumption", "org_id", "event_id", "handler"),),
        design_card=CARD,
        base_fields=False,
    )
)


# --- pd_state_transitions ---------------------------------------------------------------------


class StateTransition(BaseModel):
    model_config = _STRICT
    id: Ident
    org_id: Ident
    collection: str
    entity_id: str
    field: str
    from_state: str
    to_state: str
    version: Annotated[int, Field(ge=2)]
    actor: ActorRef
    reason: str | None = None
    at: datetime


STATE_TRANSITIONS = register(
    CollectionSpec(
        name="pd_state_transitions",
        model=StateTransition,
        owner="platform_data.transitions",
        indexes=(_uq("uq_state_transition", "org_id", "collection", "entity_id", "field", "version"),),
        design_card=CARD,
        base_fields=False,
    )
)


# --- pd_doc_counters --------------------------------------------------------------------------


class DocCounter(BaseModel):
    model_config = _STRICT
    id: Ident
    org_id: Ident
    scope: str
    doc_type: str
    year: int
    value: Annotated[int, Field(ge=1)]
    updated_at: datetime


DOC_COUNTERS = register(
    CollectionSpec(
        name="pd_doc_counters",
        model=DocCounter,
        owner="platform_data.numbering",
        indexes=(_uq("uq_doc_counter", "org_id", "scope", "doc_type", "year"),),
        design_card=CARD,
        base_fields=False,
    )
)


# --- pd_dq_findings ---------------------------------------------------------------------------


class DqFinding(BaseModel):
    model_config = _STRICT
    id: Ident
    org_id: Ident
    check: str
    severity: Literal["critical", "warning"]
    entity_key: str
    entity_type: str
    entity_id: str
    detail: Detail
    status: Literal["open", "resolved"]
    first_seen_at: datetime
    last_seen_at: datetime
    resolved_at: datetime | None = None


DQ_FINDINGS = register(
    CollectionSpec(
        name="pd_dq_findings",
        model=DqFinding,
        owner="platform_data.invariants",
        indexes=(
            _uq("uq_dq_finding", "org_id", "check", "entity_key"),
            _ix("ix_dq_open", "org_id", "status"),
        ),
        design_card=CARD,
        status_field="status",
        transitions={"open": frozenset({"resolved"}), "resolved": frozenset({"open"})},
        initial_states=frozenset({"open"}),
        base_fields=False,
    )
)


# --- pd_migration_runs ------------------------------------------------------------------------


class MigrationRun(BaseModel):
    model_config = _STRICT
    id: Ident
    org_id: Ident
    name: str
    outcome: Literal["ok", "failed"]
    detail: Detail | None = None
    ran_at: datetime


MIGRATION_RUNS = register(
    CollectionSpec(
        name="pd_migration_runs",
        model=MigrationRun,
        owner="platform_data.migrations",
        indexes=(_uq("uq_migration_run", "org_id", "name", "ran_at"),),
        design_card=CARD,
        base_fields=False,
    )
)


# --- pd_rate_counters -------------------------------------------------------------------------


class RateCounter(BaseModel):
    model_config = _STRICT
    id: Ident
    org_id: Ident
    bucket: str
    window_start: datetime
    count: Annotated[int, Field(ge=1)]
    expires_at: datetime


RATE_COUNTERS = register(
    CollectionSpec(
        name="pd_rate_counters",
        model=RateCounter,
        owner="platform_data.rate",
        indexes=(
            _uq("uq_rate_bucket", "org_id", "bucket", "window_start"),
            _ttl("ttl_rate", "expires_at", 0),
        ),
        design_card=CARD,
        base_fields=False,
        retention="ttl:expires_at",
    )
)


# --- pd_instance_flags ------------------------------------------------------------------------


class EstateFlag(BaseModel):
    model_config = _STRICT
    enabled: bool
    enabled_by: ActorRef | None = None
    enabled_at: datetime | None = None
    disabled_by: ActorRef | None = None
    disabled_at: datetime | None = None


class InstanceFlags(BaseModel):
    model_config = _STRICT
    id: Ident  # = org_id (R3)
    org_id: Ident
    estate: EstateFlag
    updated_at: datetime


INSTANCE_FLAGS = register(
    CollectionSpec(
        name="pd_instance_flags",
        model=InstanceFlags,
        owner="platform_data.flags",
        indexes=(_uq("uq_instance_flag", "org_id"),),
        design_card=CARD,
        base_fields=False,
    )
)
