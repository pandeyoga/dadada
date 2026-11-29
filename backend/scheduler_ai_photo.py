"""scheduler_ai_photo.py — analisis foto progres harian (Estora AI 2e). Pola `scheduler_p*`: satu job, galat ditangkap.

Jam 11.00 UTC = 18.00 WIB (akhir hari kerja lapangan, foto hari itu sudah masuk). Fitur mati / anggaran AI `stop`
dilewati per organisasi di `photo_progress.daily_tick`."""
import logging

logger = logging.getLogger("estora.scheduler.ai_photo")


async def photo_progress_tick() -> int:
    try:
        from ai import photo_progress
        n = await photo_progress.daily_tick()
        if n:
            logger.info("Analisis foto progres harian: %s foto", n)
        return n
    except Exception:  # noqa: BLE001 — satu job gagal tidak mematikan scheduler
        logger.exception("Job analisis foto progres gagal")
        return 0


def register(scheduler) -> list:
    jobs = [(photo_progress_tick, {"trigger": "cron", "hour": 11, "minute": 0, "id": "ai_photo_progress_daily"})]
    for fn, kw in jobs:
        scheduler.add_job(fn, max_instances=1, coalesce=True, **kw)
    return [kw["id"] for _fn, kw in jobs]
