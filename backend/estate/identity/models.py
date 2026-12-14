"""Model dan spec koleksi `estates`. Kartu desain: `backend/estate/identity/design_card.md`."""

from __future__ import annotations

from typing import Literal

from platform_data.schema import CollectionSpec, IndexSpec, register
from pydantic import BaseModel, ConfigDict, Field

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
