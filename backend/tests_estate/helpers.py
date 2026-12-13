"""Helper uji bersama tests_estate (`from helpers import ...`); tanpa impor yang butuh env Mongo."""

from __future__ import annotations

import copy
import secrets
import uuid
from typing import TYPE_CHECKING, Any

from platform_data.schema import ActorRef

if TYPE_CHECKING:
    from estate_world import OrgWorld


def auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def key() -> str:
    return secrets.token_urlsafe(16)


SYSTEM = ActorRef(type="system", id="uji")
STAFF = ActorRef(type="staff", id="u-a")


async def enable(org: Any) -> None:
    """Nyalakan flag estate untuk org dunia uji (dalam transaksi)."""
    from platform_data import flags, tx

    async def _go(s: Any) -> None:
        await flags.enable(org.org_id, STAFF, session=s)

    await tx.run_in_transaction(_go)


async def insert_outbox(*, status: str, org_id: str = "org-w", **over: Any) -> dict:
    from platform_data import collections, specs
    from platform_data.bizdate import now_utc

    now = now_utc()
    doc: dict[str, Any] = {
        "id": uuid.uuid4().hex,
        "org_id": org_id,
        "topic": "uji.topik",
        "aggregate": {"type": "uji", "id": "1"},
        "payload": {},
        "dedup_key": uuid.uuid4().hex,
        "status": status,
        "attempts": 0,
        "available_at": now,
        "lease_until": None,
        "last_error": None,
        "created_at": now,
        "updated_at": now,
        "done_at": None,
        **over,
    }
    await collections.raw(specs.OUTBOX_EVENTS).insert_one(dict(doc))
    return doc


async def insert_finding(*, status: str, org_id: str = "org-w", **over: Any) -> dict:
    from platform_data import collections, specs
    from platform_data.bizdate import now_utc

    now = now_utc()
    doc: dict[str, Any] = {
        "id": uuid.uuid4().hex,
        "org_id": org_id,
        "check": "uji_cek",
        "severity": "warning",
        "entity_key": uuid.uuid4().hex,
        "entity_type": "uji",
        "entity_id": "1",
        "detail": "uji",
        "status": status,
        "first_seen_at": now,
        "last_seen_at": now,
        "resolved_at": None,
        **over,
    }
    await collections.raw(specs.DQ_FINDINGS).insert_one(dict(doc))
    return doc


async def owner_user(org: OrgWorld) -> dict:
    """Dokumen user owner org dunia uji (untuk parameter `actor_user` alat data legacy)."""
    from db import db

    proj = {"_id": 0, "id": 1, "org_id": 1, "role": 1, "email": 1}
    u = await db.users.find_one({"org_id": org.org_id, "role": "owner"}, proj, sort=[("email", 1)])
    assert u is not None, f"owner org {org.org_id} tidak ada"
    return u


async def insert_dead_event(org_id: str) -> dict:
    return await insert_outbox(status="dead", org_id=org_id, attempts=10, last_error="uji: mati")


async def was_processed(dedup_key: str) -> bool:
    from platform_data import collections, specs

    ev = await collections.raw(specs.OUTBOX_EVENTS).find_one({"dedup_key": dedup_key})
    if ev is None:
        return False
    if ev["status"] == "done":
        return True
    return await collections.raw(specs.EVENT_CONSUMPTIONS).count_documents({"event_id": ev["id"]}) > 0


def _ok_schemas(doc: dict) -> list[dict]:
    """Skema respons 2xx (`application/json`) setiap operasi, setelah `$ref` ke components diurai."""
    comps = doc.get("components", {}).get("schemas", {})
    out: list[dict] = []
    for item in doc.get("paths", {}).values():
        for op in item.values():
            if not isinstance(op, dict):
                continue
            for code, resp in op.get("responses", {}).items():
                if not str(code).startswith("2"):
                    continue
                sch = resp.get("content", {}).get("application/json", {}).get("schema")
                if sch is None:
                    continue
                ref = sch.get("$ref")
                out.append(comps[ref.rsplit("/", 1)[-1]] if ref else sch)
    return out


def drop_property(doc: dict, name: str) -> dict:
    """Salinan dalam dengan properti `name` dibuang dari setiap skema respons 2xx."""
    new = copy.deepcopy(doc)
    for sch in _ok_schemas(new):
        sch.get("properties", {}).pop(name, None)
    return new


def add_optional_property(doc: dict, name: str) -> dict:
    """Salinan dalam: properti `name` (string) ditambahkan ke tiap skema respons 2xx, bukan `required`."""
    new = copy.deepcopy(doc)
    for sch in _ok_schemas(new):
        sch.setdefault("properties", {})[name] = {"type": "string"}
    return new
