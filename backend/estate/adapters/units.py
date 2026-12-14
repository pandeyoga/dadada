"""Adapter data legacy proyek/unit: satu-satunya jalan estate ke koleksi `projects` (impor malas)."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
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


@dataclass(frozen=True)
class UnitRef:
    id: str
    code: str
    project_id: str
    cluster_id: str | None


_UNIT_FIELDS = {"_id": 0, "id": 1, "code": 1, "project_id": 1, "cluster_id": 1}


def _ref(doc: Mapping[str, Any]) -> UnitRef:
    return UnitRef(
        id=doc["id"],
        code=doc.get("code") or "",
        project_id=doc.get("project_id") or "",
        cluster_id=doc.get("cluster_id") or None,
    )


async def get_unit(org_id: str, unit_id: str, *, session: Any = None) -> UnitRef | None:
    from db import db

    doc = await db.units.find_one({"id": unit_id, "org_id": org_id}, _UNIT_FIELDS, session=session)
    return _ref(doc) if doc else None


async def list_units(
    org_id: str, project_id: str, cluster_id: str | None = None, *, session: Any = None
) -> list[UnitRef]:
    from db import db

    q: dict[str, Any] = {"org_id": org_id, "project_id": project_id}
    if cluster_id is not None:
        q["cluster_id"] = cluster_id
    cur = db.units.find(q, _UNIT_FIELDS, session=session).sort("code", 1)
    return [_ref(d) async for d in cur]
