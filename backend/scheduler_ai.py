"""scheduler_ai.py — job terjadwal Estora AI (zona WIB). Tambah job baru cukup dengan satu entri di `JOBS`.

Semua job menangkap galatnya sendiri dan melewati organisasi yang fiturnya mati atau anggaran AI-nya `stop`
(lihat `ai.budget_guard.ai_ready`)."""
import logging

logger = logging.getLogger("estora.scheduler_ai")
TZ = "Asia/Jakarta"


async def budget_guard_job():
    from ai import budget_guard
    return await budget_guard.daily_tick()


async def briefing_job():
    from ai import briefing
    return await briefing.daily_tick()


async def weekly_job():
    from ai import briefing
    return await briefing.weekly_tick()


JOBS = [
    (budget_guard_job, {"hour": 5, "minute": 50, "id": "ai_budget_guard_daily"}),
    (briefing_job, {"hour": 6, "minute": 40, "id": "ai_briefing_daily"}),
    (weekly_job, {"day_of_week": "mon", "hour": 7, "minute": 10, "id": "ai_weekly_report"}),
]


def register(scheduler) -> list:
    for fn, kw in JOBS:
        scheduler.add_job(fn, "cron", timezone=TZ, max_instances=1, coalesce=True, misfire_grace_time=3600, **kw)
    return [kw["id"] for _fn, kw in JOBS]
