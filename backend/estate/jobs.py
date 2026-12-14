"""Job latar estate (R13). Semua job menelan galat: legacy tidak boleh terganggu."""

from __future__ import annotations

import logging
from dataclasses import replace
from datetime import datetime, timezone
from typing import Any

from platform_data import bizdate, flags, invariants, outbox, tx
from platform_data.schema import ActorRef

log = logging.getLogger("estate.jobs")
RECONCILE_JOB_ID = "estate_handover_reconcile"
MEMBER_SWEEP_JOB_ID = "estate_member_validity_sweep"
JOB_IDS = (
    "estate_outbox_dispatch",
    "estate_outbox_alerts",
    "estate_invariants_nightly",
    RECONCILE_JOB_ID,
    MEMBER_SWEEP_JOB_ID,
)
MEMBER_SWEEP_MINUTES = 15
LAG_WARN_SECONDS = 60.0
RECONCILE_MINUTES = 15
RECONCILE_BATCH = 100  # publish maksimal per transaksi
_LOOKUP_CHUNK = 100  # = repo.MAX_LIMIT; satu BAST paling banyak satu kepemilikan/tautan
_SCHEDULER: Any = None


async def _active_orgs() -> list[str]:
    if not tx.available():
        return []
    return list(await flags.enabled_orgs())


async def outbox_dispatch_job() -> None:
    try:
        orgs = await _active_orgs()
        if orgs:
            await outbox.dispatch_once(org_ids=orgs)
    except Exception:  # noqa: BLE001
        log.exception("estate: dispatch outbox gagal")


async def outbox_alerts_job() -> None:
    try:
        for org in await _active_orgs():
            await invariants.run(org, ["PD-01"])
            age = (await outbox.stats(org))["oldest_pending_age_seconds"]
            lag = max(0.0, age or 0.0)
            if lag > LAG_WARN_SECONDS:
                log.warning("estate: outbox lag %.0f detik (org %s)", lag, org)
    except Exception:  # noqa: BLE001
        log.exception("estate: peringatan outbox gagal")


async def invariants_nightly_job() -> None:
    try:
        for org in await _active_orgs():
            await invariants.run(org)
    except Exception:  # noqa: BLE001
        log.exception("estate: invarian malam gagal")


# --- rekonsiliasi BAST (DD-23, DD-25, M-13) --------------------------------------------------


async def _with_field(spec: Any, ctx: Any, field: str, ids: list[str], extra: dict) -> set[str]:
    """Nilai `field` (id BAST) yang punya dokumen `spec` cocok `extra`, dicari per potongan 100."""
    from platform_data import repo

    out: set[str] = set()
    r = repo.scoped(spec, ctx)
    for i in range(0, len(ids), _LOOKUP_CHUNK):
        chunk = ids[i : i + _LOOKUP_CHUNK]
        rows = await r.find({field: {"$in": chunk}, **extra}, limit=_LOOKUP_CHUNK)
        out |= {d[field] for d in rows}
    return out


async def _missing_events(org_id: str) -> list[tuple[str, str, str]]:
    """(topik, id BAST, id unit) yang perlu dicatat ulang untuk unit di semua cakupan aktif."""
    from platform_data import repo

    from estate.adapters import handover, units
    from estate.identity import queries
    from estate.identity.household_models import OWNERSHIPS, PENDING_LINKS

    ctx = repo.Ctx(org_id=org_id, actor=ActorRef(type="system", id="handover_reconcile"))
    cancelled_items: list[tuple[str, str, str]] = []
    issued_items: list[tuple[str, str, str]] = []
    for est in await queries.list_estates(ctx):
        unit_ids: set[str] = set()
        for sc in await queries.list_scopes(ctx, est["id"], status="active"):
            unit_ids |= {u.id for u in await units.list_units(org_id, sc["project_id"], sc["cluster_id"])}
        if not unit_ids:
            continue
        ectx = replace(ctx, estate_id=est["id"])
        uids = sorted(unit_ids)
        cancelled = await handover.for_units(org_id, uids, "cancelled")
        live_owned = await _with_field(
            OWNERSHIPS, ectx, "handover_id", [h.id for h in cancelled], {"status": "active"}
        )
        cancelled_items += [("handover.cancelled", h.id, h.unit_id) for h in cancelled if h.id in live_owned]
        issued = await handover.for_units(org_id, uids, "issued")
        ids = [h.id for h in issued]
        owned = await _with_field(OWNERSHIPS, ectx, "handover_id", ids, {})
        linked = await _with_field(PENDING_LINKS, ctx, "handover_id", ids, {"status": "open"})
        issued_items += [
            ("handover.issued", h.id, h.unit_id) for h in issued if h.id not in owned and h.id not in linked
        ]
    # Pembatalan lebih dulu: BAST terbit ulang di unit yang sama menunggu kepemilikan lama berakhir.
    return cancelled_items + issued_items


async def _publish_batches(org_id: str, items: list[tuple[str, str, str]]) -> int:
    """Catat event (dedup sama dengan hook legacy); maksimal `RECONCILE_BATCH` per transaksi."""
    total = 0
    for i in range(0, len(items), RECONCILE_BATCH):
        chunk = items[i : i + RECONCILE_BATCH]

        async def fn(s: Any, chunk: list[tuple[str, str, str]] = chunk) -> int:
            n = 0
            for topic, hid, unit_id in chunk:
                state = topic.split(".", 1)[1]
                if await outbox.publish(
                    s,
                    org_id=org_id,
                    topic=topic,
                    aggregate={"type": "unit_handover", "id": hid},
                    payload={"handover_id": hid, "unit_id": unit_id, "source": "reconcile"},
                    dedup_key=f"handover:{hid}:{state}",
                ):
                    n += 1
            return n

        total += await tx.run_in_transaction(fn)
    return total


async def reconcile_handovers_once(org_id: str) -> int:
    """BAST `issued` tanpa kepemilikan/tautan `open` dan BAST `cancelled` yang kepemilikannya masih
    `active` di unit cakupan aktif -> event outbox. Mengembalikan jumlah event baru."""
    return await _publish_batches(org_id, await _missing_events(org_id))


async def handover_reconcile_job() -> None:
    try:
        for org in await _active_orgs():
            try:
                await reconcile_handovers_once(org)
            except Exception:  # noqa: BLE001 - satu org rusak tak menghentikan org lain
                log.exception("estate: rekonsiliasi BAST gagal (org %s)", org)
    except Exception:  # noqa: BLE001
        log.exception("estate: rekonsiliasi BAST gagal")


async def member_validity_sweep_job() -> None:
    """Undangan lewat 72 jam dan anggota yang `valid_until`-nya lewat (zona kawasan) -> `expired`."""
    try:
        from estate.identity import member_service

        for org in await _active_orgs():
            try:
                await member_service.sweep_validity(org, bizdate.now_utc())
            except Exception:  # noqa: BLE001 - satu org rusak tak menghentikan org lain
                log.exception("estate: penyapu masa berlaku anggota gagal (org %s)", org)
    except Exception:  # noqa: BLE001
        log.exception("estate: penyapu masa berlaku anggota gagal")


def wake_reconcile() -> None:
    """Jalankan rekonsiliasi segera (mis. setelah estate dinyalakan). Job yang dijeda tetap dijeda.
    Tidak pernah melempar."""
    try:
        sched = _SCHEDULER
        if sched is None:
            return
        job = sched.get_job(RECONCILE_JOB_ID)
        if job is None or job.next_run_time is None:
            return
        sched.modify_job(RECONCILE_JOB_ID, next_run_time=datetime.now(timezone.utc))  # noqa: UP017
    except Exception:  # noqa: BLE001
        log.exception("estate: membangunkan rekonsiliasi BAST gagal")


def register(scheduler) -> list[str]:
    global _SCHEDULER
    scheduler.add_job(
        outbox_dispatch_job, "interval", seconds=2, id=JOB_IDS[0], max_instances=1, coalesce=True
    )
    scheduler.add_job(
        outbox_alerts_job, "interval", seconds=60, id=JOB_IDS[1], max_instances=1, coalesce=True
    )
    scheduler.add_job(
        invariants_nightly_job, "cron", hour=19, minute=30, id=JOB_IDS[2], max_instances=1, coalesce=True
    )
    scheduler.add_job(
        handover_reconcile_job,
        "interval",
        minutes=RECONCILE_MINUTES,
        id=RECONCILE_JOB_ID,
        max_instances=1,
        coalesce=True,
    )
    scheduler.add_job(
        member_validity_sweep_job,
        "interval",
        minutes=MEMBER_SWEEP_MINUTES,
        id=MEMBER_SWEEP_JOB_ID,
        max_instances=1,
        coalesce=True,
    )
    outbox.set_waker(
        lambda: scheduler.modify_job(JOB_IDS[0], next_run_time=datetime.now(timezone.utc))  # noqa: UP017
    )
    _SCHEDULER = scheduler
    return list(JOB_IDS)
