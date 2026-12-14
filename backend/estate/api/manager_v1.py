"""Rute manager v1: nyalakan/matikan fitur kawasan dan baca kawasan."""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from platform_data import errors, flags, idempotency
from platform_data.schema import ActorRef
from pydantic import BaseModel, ConfigDict

from estate import jobs
from estate.adapters import staff_auth
from estate.api.deps import IdemRequest, ctx_of, gate, require_idempotency, require_org_owner
from estate.identity import queries
from estate.identity.models import EscalationContact, EstateSettings

log = logging.getLogger("estate.api.manager_v1")
router = APIRouter(prefix="/api/manager/v1", tags=["estate-manager"])

_GATE_ENABLE = Depends(gate(write=True, require_enabled=False))
_GATE_READ = Depends(gate(write=False))
_IDEM_ENABLE = Depends(require_idempotency("manager.v1.instance.estate-enable"))


class EstateOut(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    id: str
    code: str
    name: str
    kind: str
    timezone: str
    status: str
    go_live_period: str | None
    project_id: str
    version: int
    escalation_contacts: list[EscalationContact]
    settings: EstateSettings


@router.post(
    "/instance/estate-enable",
    openapi_extra={"x-authz": "org_owner", "x-money": False, "x-scope": "none"},
)
async def estate_enable(
    user: staff_auth.StaffUser = Depends(require_org_owner),
    _gate: staff_auth.StaffUser = _GATE_ENABLE,
    idem: IdemRequest = _IDEM_ENABLE,
) -> JSONResponse:
    actor = ActorRef(type="staff", id=user.user_id)

    async def fn(session):
        doc = await flags.enable(user.org_id, actor, session=session)
        enabled_at = doc["estate"]["enabled_at"]
        return 200, {"estate_enabled": True, "enabled_at": enabled_at.isoformat()}

    status, body, replayed = await idempotency.execute(
        org_id=idem.org_id,
        actor_key=idem.actor_key,
        route=idem.route,
        key=idem.key,
        body_hash=idem.body_hash,
        fn=fn,
    )
    if not replayed:
        await staff_auth.audit(user, "estate_enable", "instance", user.org_id)
    try:  # isi rumah tangga dari BAST lama segera (DD-28); tak pernah menggagalkan permintaan
        jobs.wake_reconcile()
    except Exception:  # noqa: BLE001
        log.exception("estate: membangunkan rekonsiliasi setelah enable gagal")
    return JSONResponse(status_code=status, content=body)


@router.post(
    "/instance/estate-disable",
    openapi_extra={"x-authz": "org_owner", "x-money": False, "x-scope": "none"},
)
async def estate_disable(user: staff_auth.StaffUser = Depends(require_org_owner)) -> JSONResponse:
    await flags.disable(user.org_id, ActorRef(type="staff", id=user.user_id))
    await staff_auth.audit(user, "estate_disable", "instance", user.org_id)
    return JSONResponse(status_code=200, content={"estate_enabled": False})


@router.get(
    "/estates/{eid}",
    response_model=EstateOut,
    openapi_extra={"x-authz": "org_owner", "x-money": False, "x-scope": "estate"},
)
async def get_estate(
    eid: str,
    user: staff_auth.StaffUser = Depends(require_org_owner),
    _gate: staff_auth.StaffUser = _GATE_READ,
) -> EstateOut:
    doc = await queries.get_estate(ctx_of(user), eid)
    if doc is None:
        raise errors.NotFound()
    return EstateOut(**{k: doc[k] for k in EstateOut.model_fields})
