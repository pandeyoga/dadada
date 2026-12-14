"""Satu-satunya permukaan estate untuk legacy.

Tidak pernah melempar, kecuali kontrak gagal-tertutup rujukan.
"""

from __future__ import annotations

import asyncio
import importlib
import logging
from collections.abc import Mapping
from typing import Any

from fastapi import Depends, FastAPI
from platform_data import collections, flags, indexes, outbox, readiness, registry, schema, tx

from estate import api as estate_api
from estate import jobs
from estate.api import errors as api_errors
from estate.api.deps import require_same_origin

log = logging.getLogger("estate.public_api")
HOOK_TIMEOUT_S = 2.0
HANDOVER_STATES = frozenset({"issued", "cancelled"})
ROUTE_PREFIXES = ("/api/estate", "/api/resident/v1", "/api/guard/v1", "/api/manager/v1", "/api/partner/v1")


def _load_estate_specs() -> None:
    from estate import spec_modules

    for m in spec_modules.SPEC_MODULES:
        try:
            importlib.import_module(m)
        except Exception:  # noqa: BLE001
            log.exception("estate: modul spec %s gagal dimuat", m)


def _load_estate_handlers() -> None:
    """Modul handler mendaftarkan `@outbox.handler` saat diimpor. Galat dicatat, tidak dilempar."""
    from estate import handler_modules

    for m in handler_modules.HANDLER_MODULES:
        try:
            importlib.import_module(m)
        except Exception:  # noqa: BLE001
            log.exception("estate: modul handler %s gagal dimuat", m)


_load_estate_specs()
_load_estate_handlers()


def register(app: FastAPI) -> None:
    try:
        api_errors.install(app)
    except Exception:  # noqa: BLE001
        log.exception("estate: pasang handler galat gagal")
    for r in list(estate_api.ROUTERS):
        try:
            app.include_router(r, dependencies=[Depends(require_same_origin)])  # CSRF, ADR 0014
        except Exception:  # noqa: BLE001
            log.exception("estate: pasang router gagal")


async def startup() -> None:
    try:
        await tx.detect()
        problems = await indexes.install_all(registry.load_all())
        for p in problems or []:
            log.warning("estate: pemasangan skema: %s %s %s", p.code, p.collection, p.detail)
    except Exception:  # noqa: BLE001
        log.exception("estate: startup gagal")
    finally:
        try:
            readiness.invalidate()
        except Exception:  # noqa: BLE001
            log.exception("estate: invalidate gagal")


def register_jobs(scheduler) -> None:
    try:
        jobs.register(scheduler)
    except Exception:  # noqa: BLE001
        log.exception("estate: daftar job gagal")


async def ready() -> dict:
    try:
        r = await readiness.check()
        return {
            "ready": bool(r.ready),
            "problems": [{"code": p.code} for p in r.problems],
            "warnings": [{"code": w["code"], "value": w["value"]} for w in r.warnings],
        }
    except Exception:  # noqa: BLE001
        log.exception("estate: ready gagal")
        return {"ready": False, "problems": [{"code": "check_failed"}], "warnings": []}


def owned_collections() -> frozenset[str]:
    try:
        return frozenset(s.name for s in registry.load_all())
    except Exception:  # noqa: BLE001
        log.exception("estate: owned_collections gagal")
        return frozenset()


def _ref_specs(kind: str) -> list[tuple[schema.CollectionSpec, str]]:
    if kind not in schema.LEGACY_REF_KINDS:
        raise ValueError(f"kind asing: {kind}")
    return [(s, s.legacy_refs[kind]) for s in registry.load_all() if kind in s.legacy_refs]


async def is_referenced(kind: str, id: str, *, org_id: str) -> bool:  # noqa: A002
    try:
        for spec, fld in _ref_specs(kind):
            if await collections.raw(spec).find_one({fld: id, "org_id": org_id}, {"_id": 1}) is not None:
                return True
        return False
    except Exception:  # noqa: BLE001
        log.exception("estate: is_referenced gagal (gagal-tertutup)")
        return True


async def referenced_ids(kind: str, org_id: str) -> set[str] | None:
    try:
        out: set[str] = set()
        for spec, fld in _ref_specs(kind):
            out |= set(await collections.raw(spec).distinct(fld, {"org_id": org_id}))
        return out
    except Exception:  # noqa: BLE001
        log.exception("estate: referenced_ids gagal (gagal-tertutup)")
        return None


async def _publish_handover(handover: Mapping[str, Any], state: str) -> None:
    org_id = handover["org_id"]
    if not tx.available() or not await flags.is_enabled(org_id):
        return
    hid = handover["id"]
    await outbox.publish_standalone(
        org_id=org_id,
        topic=f"handover.{state}",
        aggregate={"type": "unit_handover", "id": hid},
        payload={"handover_id": hid, "unit_id": handover["unit_id"], "source": "hook"},
        dedup_key=f"handover:{hid}:{state}",
    )


async def record_handover_event(handover: Mapping[str, Any], state: str) -> None:
    """Hook BAST legacy (perubahan #2): event outbox tanpa transaksi. Tidak pernah melempar.

    Dibatasi `HOOK_TIMEOUT_S`. `CancelledError` milik pemanggil dibiarkan lewat."""
    if state not in HANDOVER_STATES:
        return
    try:
        await asyncio.wait_for(_publish_handover(handover, state), HOOK_TIMEOUT_S)
    except TimeoutError:
        log.warning("estate: hook BAST %s (%s) melewati %.1f dtk", handover.get("id"), state, HOOK_TIMEOUT_S)
    except Exception:  # noqa: BLE001
        log.exception("estate: hook BAST %s (%s) gagal", handover.get("id"), state)
