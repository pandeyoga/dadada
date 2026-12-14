"""TenantRepo: scope org/estate otomatis, tulis wajib dalam transaksi, patch CAS menurut versi."""

from __future__ import annotations

import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError

from platform_data import collections, errors, schema
from platform_data.bizdate import now_utc
from platform_data.schema import ActorRef, CollectionSpec

MAX_LIMIT = 100
_NO_ID = {"_id": 0}


@dataclass(frozen=True)
class Ctx:
    org_id: str
    actor: ActorRef
    estate_id: str | None = None


def scoped(spec: CollectionSpec | str, ctx: Ctx) -> TenantRepo:
    if isinstance(spec, str):
        spec = schema.get(spec)
    where = {"collection": spec.name}
    if not isinstance(ctx.org_id, str) or not ctx.org_id:
        raise errors.ScopeError("org_id kosong", context=where)
    if not isinstance(ctx.actor, ActorRef):
        raise errors.ScopeError("actor harus ActorRef", context=where)
    if ctx.estate_id is not None and (not isinstance(ctx.estate_id, str) or not ctx.estate_id):
        raise errors.ScopeError("estate_id harus string tidak kosong", context=where)
    if not spec.base_fields:
        raise errors.ScopeError("spec tanpa field dasar tidak bisa lewat repo.scoped", context=where)
    if spec.estate_scoped and not ctx.estate_id:
        raise errors.ScopeError("estate_id wajib untuk koleksi estate_scoped", context=where)
    return TenantRepo(spec, ctx)


_FORBIDDEN_OPS = frozenset({"$where", "$function", "$accumulator"})


def _reject_js(node: Any) -> None:
    """Tolak operator JS sisi-server di filter pemanggil (dict/list bersarang)."""
    if isinstance(node, Mapping):
        for k, v in node.items():
            if k in _FORBIDDEN_OPS:
                raise ValueError(f"operator {k} dilarang di filter")
            _reject_js(v)
    elif isinstance(node, (list, tuple)):
        for v in node:
            _reject_js(v)


def _require_tx(session: Any) -> None:
    if session is None or not session.in_transaction:
        raise errors.TxRequired("tulis repo wajib di dalam transaksi")


class TenantRepo:
    def __init__(self, spec: CollectionSpec, ctx: Ctx) -> None:
        self.spec = spec
        self.ctx = ctx

    def scope_filter(self) -> dict:
        f: dict[str, Any] = {"org_id": self.ctx.org_id}
        if self.spec.estate_scoped:
            f["estate_id"] = self.ctx.estate_id
        return f

    def _filter(self, extra: Mapping | None) -> dict:
        scope = self.scope_filter()
        _reject_js(extra)
        return {"$and": [scope, dict(extra)]} if extra else scope

    def _coll(self) -> Any:
        return collections.raw(self.spec)

    async def get(self, id: str, *, session: Any = None) -> dict | None:  # noqa: A002
        return await self._coll().find_one(self._filter({"id": id}), _NO_ID, session=session)

    async def find(
        self,
        filter: Mapping | None = None,  # noqa: A002
        *,
        sort: Sequence[tuple[str, int]] | None = None,
        limit: int = MAX_LIMIT,
        session: Any = None,
    ) -> list[dict]:
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= MAX_LIMIT:
            raise ValueError(f"limit harus 1..{MAX_LIMIT}")
        cur = self._coll().find(self._filter(filter), _NO_ID, session=session)
        if sort:
            cur = cur.sort(list(sort))
        return await cur.limit(limit).to_list(length=limit)

    async def count(self, filter: Mapping | None = None, *, session: Any = None) -> int:  # noqa: A002
        return await self._coll().count_documents(self._filter(filter), session=session)

    async def insert(self, model: BaseModel, *, session: Any) -> dict:
        _require_tx(session)
        if type(model) is not self.spec.model:
            raise TypeError(f"model harus {self.spec.model.__name__}, bukan {type(model).__name__}")
        data = model.model_dump()
        sf = self.spec.status_field
        if sf and data.get(sf) not in self.spec.initial_states:
            raise errors.IllegalTransition(
                f"status awal {data.get(sf)!r} tidak diizinkan", context={"collection": self.spec.name}
            )
        now = now_utc()
        doc: dict[str, Any] = {
            **data,
            "id": str(uuid.uuid4()),
            "org_id": self.ctx.org_id,
            "version": 1,
            "created_at": now,
            "updated_at": now,
            "created_by": self.ctx.actor.model_dump(),
        }
        if self.spec.estate_scoped:
            doc["estate_id"] = self.ctx.estate_id
        if self.spec.status_field:
            doc["history"] = []
        try:
            await self._coll().insert_one(doc, session=session)
        except DuplicateKeyError:
            raise errors.Duplicate(context={"collection": self.spec.name}) from None
        doc.pop("_id", None)
        return doc

    async def patch(
        self,
        id: str,
        fields: Mapping[str, Any],
        *,
        expected_version: int,
        session: Any,  # noqa: A002
    ) -> dict:
        _require_tx(session)
        if not fields:
            raise ValueError("fields kosong")
        bad = set(fields) - self.spec.patchable
        if bad:
            raise ValueError(f"field tidak boleh di-patch: {sorted(bad)}")
        values = schema.validate_fields(self.spec, fields)
        flt = self._filter({"id": id, "version": expected_version})
        try:
            doc = await self._coll().find_one_and_update(
                flt,
                {"$set": {**values, "updated_at": now_utc()}, "$inc": {"version": 1}},
                projection=_NO_ID,
                return_document=ReturnDocument.AFTER,
                session=session,
            )
        except DuplicateKeyError:
            raise errors.Duplicate(context={"collection": self.spec.name}) from None
        if doc is not None:
            return doc
        if await self.get(id, session=session) is None:
            raise errors.NotFound(context={"collection": self.spec.name})
        raise errors.StateConflict(context={"collection": self.spec.name})
