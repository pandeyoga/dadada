"""Model dan spec `access_audit_logs` (append-only; R2: ditarik maju dari F ke F2).

Kartu desain: `backend/estate/compliance/design_card.md`. Penulis tunggal: `estate.compliance.service`.
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from platform_data.schema import ActorRef, CollectionSpec, IndexSpec, register
from pydantic import BaseModel, ConfigDict, Field

_STRICT = ConfigDict(extra="forbid", strict=True)
_CARD = "backend/estate/compliance/design_card.md"
_TARGET_TYPE = r"^[a-z][a-z_]{1,39}$"

AccessAction = Literal["reveal_phone", "export", "view_receipt_other", "staff_login_code"]


class AccessTarget(BaseModel):
    """Objek yang diakses, mis. `household_member` (kode masuk staf)."""

    model_config = _STRICT
    type: str = Field(pattern=_TARGET_TYPE)
    id: str = Field(min_length=1, max_length=64)


class AccessAudit(BaseModel):
    model_config = _STRICT
    actor: ActorRef
    action: AccessAction
    target: AccessTarget
    reason: str = Field(min_length=1, max_length=200)
    at: datetime
    ip_hash: str | None = Field(None, min_length=1, max_length=128)
    purge_after: datetime


ACCESS_AUDIT = register(
    CollectionSpec(
        name="access_audit_logs",
        model=AccessAudit,
        owner="estate.compliance.service",
        retention="2y",
        indexes=(
            IndexSpec(
                "uq_access_audit",
                (("org_id", 1), ("actor.id", 1), ("action", 1), ("at", 1)),
                unique=True,
                business_key=True,
            ),
            IndexSpec("ix_access_target", (("org_id", 1), ("target.id", 1), ("at", 1))),
            IndexSpec("ttl_access_purge", (("purge_after", 1),), ttl_seconds=0),
        ),
        design_card=_CARD,
    )
)
