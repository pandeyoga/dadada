"""Model dan spec `resident_notifications` (R2: ditarik maju dari E ke F2).

Kartu desain: `backend/estate/communication/design_card.md`. Penulis tunggal: `estate.communication.service`.
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from platform_data.schema import CollectionSpec, IndexSpec, register
from pydantic import BaseModel, ConfigDict, Field

_STRICT = ConfigDict(extra="forbid", strict=True)
_CARD = "backend/estate/communication/design_card.md"
_REF_TYPE = r"^[a-z][a-z_]{1,39}$"

NotificationKind = Literal["step_up_notice", "member_invited", "household_status"]


class NotificationRef(BaseModel):
    """Objek yang dirujuk notifikasi (tujuan navigasi klien), mis. `household` atau `household_member`."""

    model_config = _STRICT
    type: str = Field(pattern=_REF_TYPE)
    id: str = Field(min_length=1, max_length=64)


class ResidentNotification(BaseModel):
    model_config = _STRICT
    portal_user_id: str = Field(min_length=1)
    household_id: str | None = Field(None, min_length=1)
    kind: NotificationKind
    title: str = Field(min_length=1, max_length=120)
    body: str = Field(min_length=1, max_length=1000)
    ref: NotificationRef
    dedup_key: str = Field(min_length=1, max_length=200)
    read_at: datetime | None = None
    purge_after: datetime


NOTIFICATIONS = register(
    CollectionSpec(
        name="resident_notifications",
        model=ResidentNotification,
        owner="estate.communication.service",
        patchable=frozenset({"read_at"}),
        retention="180d",
        indexes=(
            IndexSpec("uq_notif_dedup", (("org_id", 1), ("dedup_key", 1)), unique=True, business_key=True),
            IndexSpec(
                "ix_notif_user", (("org_id", 1), ("portal_user_id", 1), ("read_at", 1), ("created_at", 1))
            ),
            IndexSpec("ttl_notif_purge", (("purge_after", 1),), ttl_seconds=0),
        ),
        design_card=_CARD,
    )
)
