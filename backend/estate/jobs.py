"""Job latar estate (R13). Semua job menelan galat: legacy tidak boleh terganggu."""

from __future__ import annotations

import logging
from datetime import datetime, timezone

from platform_data import flags, invariants, outbox, tx

log = logging.getLogger("estate.jobs")
JOB_IDS = ("estate_outbox_dispatch", "estate_outbox_alerts", "estate_invariants_nightly")
LAG_WARN_SECONDS = 60.0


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


def register(scheduler) -> list[str]:
    scheduler.add_job(
        outbox_dispatch_job, "interval", seconds=2, id=JOB_IDS[0], max_instances=1, coalesce=True
    )
    scheduler.add_job(
        outbox_alerts_job, "interval", seconds=60, id=JOB_IDS[1], max_instances=1, coalesce=True
    )
    scheduler.add_job(
        invariants_nightly_job, "cron", hour=19, minute=30, id=JOB_IDS[2], max_instances=1, coalesce=True
    )
    outbox.set_waker(
        lambda: scheduler.modify_job(JOB_IDS[0], next_run_time=datetime.now(timezone.utc))  # noqa: UP017
    )
    return list(JOB_IDS)
