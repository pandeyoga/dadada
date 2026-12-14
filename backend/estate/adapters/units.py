"""Adapter data legacy proyek/unit: satu-satunya jalan estate ke koleksi `projects` (impor malas)."""

from __future__ import annotations

from typing import Any


async def project_exists(org_id: str, project_id: str, *, session: Any = None) -> bool:
    from db import db

    doc = await db.projects.find_one({"id": project_id, "org_id": org_id}, {"_id": 1}, session=session)
    return doc is not None


async def cluster_exists(org_id: str, project_id: str, cluster_id: str, *, session: Any = None) -> bool:
    from db import db

    doc = await db.clusters.find_one(
        {"id": cluster_id, "org_id": org_id, "project_id": project_id}, {"_id": 1}, session=session
    )
    return doc is not None
