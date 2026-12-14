"""Penulis tunggal `access_audit_logs` (append-only): satu baris per akses data pribadi oleh staf.

Hanya `insert` di sesi transaksi pemanggil, sehingga baris log ikut batal bila efek yang dicatatnya batal.
Kartu desain: `design_card.md`.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import replace
from datetime import timedelta
from typing import Any

from platform_data import bizdate, repo

from estate.compliance.models import ACCESS_AUDIT, AccessAction, AccessAudit, AccessTarget

RETENTION_DAYS = 730  # 2 tahun (Global Constraints F2)
RETENTION = timedelta(days=RETENTION_DAYS)


async def record_access(
    ctx: repo.Ctx,
    *,
    action: AccessAction,
    target: Mapping[str, str],
    reason: str,
    ip_hash: str | None,
    session: Any,
) -> dict:
    """Satu baris log akses atas nama `ctx.actor`; `at` = sekarang, `purge_after` = `at` + 2 tahun (TTL).

    Kunci bisnis `(org_id, actor.id, action, at)`: aktor yang sama tidak mencatat aksi yang sama dua kali
    pada milidetik yang sama (`Duplicate`)."""
    at = bizdate.now_utc()
    row = AccessAudit(
        actor=ctx.actor,
        action=action,
        target=AccessTarget(**target),
        reason=reason,
        at=at,
        ip_hash=ip_hash,
        purge_after=at + RETENTION,
    )
    return await repo.scoped(ACCESS_AUDIT, replace(ctx, estate_id=None)).insert(row, session=session)
