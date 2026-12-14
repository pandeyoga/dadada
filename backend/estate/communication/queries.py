"""Baca `resident_notifications` (selalu terscope org dan `portal_user_id` pemiliknya)."""

from __future__ import annotations

from typing import Any, TypedDict

from platform_data import errors, repo
from platform_data.schema import ActorRef

from estate.communication.models import NOTIFICATIONS

_READER = ActorRef(type="system", id="communication-read")
_NEWEST = [("created_at", -1), ("id", -1)]


class Page(TypedDict):
    items: list[dict]
    next_cursor: str | None


def _older(mine: dict[str, Any], doc: dict) -> dict[str, Any]:
    """Notifikasi login ini yang urut sesudah `doc` dalam urutan terbaru-dulu."""
    at = doc["created_at"]
    return {**mine, "$or": [{"created_at": {"$lt": at}}, {"created_at": at, "id": {"$lt": doc["id"]}}]}


async def list_notifications(org_id: str, portal_user_id: str, *, cursor: str | None, limit: int) -> Page:
    """Satu halaman notifikasi milik login ini, terbaru dulu (`created_at`, lalu `id`, menurun).

    `cursor` = `id` notifikasi terakhir halaman sebelumnya. Kursor yang bukan notifikasi login ini (tidak ada,
    atau milik warga lain) -> `InvalidRequest` (422), tanpa membedakan keduanya."""
    notes = repo.scoped(NOTIFICATIONS, repo.Ctx(org_id=org_id, actor=_READER))
    mine: dict[str, Any] = {"portal_user_id": portal_user_id}
    flt = mine
    if cursor is not None:
        found = await notes.find({**mine, "id": cursor}, limit=1)
        if not found:
            raise errors.InvalidRequest("Kursor tidak valid.")
        flt = _older(mine, found[0])
    items = await notes.find(flt, sort=_NEWEST, limit=limit)
    if len(items) < limit:
        return {"items": items, "next_cursor": None}
    # Halaman penuh: `limit` bisa 100 (= batas repo), jadi intip satu baris sesudahnya.
    more = await notes.find(_older(mine, items[-1]), sort=_NEWEST, limit=1)
    return {"items": items, "next_cursor": items[-1]["id"] if more else None}
