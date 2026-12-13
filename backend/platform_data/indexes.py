"""Pasang dan verifikasi validator `$jsonSchema` + indeks tiap spec. `install_all` tidak pernah melempar."""

from __future__ import annotations

import logging
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from platform_data import collections, registry, schema
from platform_data.schema import CollectionSpec, IndexSpec

logger = logging.getLogger("platform_data.indexes")


@dataclass(frozen=True)
class Problem:
    code: str
    collection: str
    detail: str


def _specs(specs: Iterable[CollectionSpec] | None) -> list[CollectionSpec]:
    return list(registry.load_all() if specs is None else specs)


def _index_kwargs(ix: IndexSpec) -> dict[str, Any]:
    kw: dict[str, Any] = {"name": ix.name, "unique": ix.unique}
    if ix.partial is not None:
        kw["partialFilterExpression"] = dict(ix.partial)
    if ix.ttl_seconds is not None:
        kw["expireAfterSeconds"] = ix.ttl_seconds
    return kw


async def _install_one(spec: CollectionSpec) -> None:
    db = collections.database()
    opts = {"validator": schema.validator(spec), "validationLevel": "strict", "validationAction": "error"}
    if await db.list_collection_names(filter={"name": spec.name}):
        await db.command({"collMod": spec.name, **opts})
    else:
        await db.create_collection(spec.name, **opts)
    coll = collections.raw(spec)
    for ix in spec.indexes:
        await coll.create_index(list(ix.keys), **_index_kwargs(ix))


async def install_all(specs: Iterable[CollectionSpec] | None = None) -> list[Problem]:
    problems: list[Problem] = []
    try:
        todo = _specs(specs)
    except Exception as e:  # noqa: BLE001 - install tidak boleh menjatuhkan startup
        logger.warning("pemasangan skema: daftar spec gagal dimuat: %s", e)
        return [Problem("install_failed", "-", str(e))]
    for spec in todo:
        try:
            await _install_one(spec)
        except Exception as e:  # noqa: BLE001
            logger.warning("pemasangan skema %s gagal: %s", spec.name, e)
            problems.append(Problem("install_failed", spec.name, str(e)))
    return problems


def _norm_keys(keys: Iterable[Any]) -> list[tuple[str, int]]:
    return [(str(k), int(v)) for k, v in keys]


async def _verify_one(spec: CollectionSpec) -> list[Problem]:
    out: list[Problem] = []
    db = collections.database()
    infos = [c async for c in await db.list_collections(filter={"name": spec.name})]
    if not infos:
        out.append(Problem("validator_missing", spec.name, "koleksi belum ada"))
        out += [Problem("index_missing", spec.name, ix.name) for ix in spec.indexes]
        return out
    options = infos[0].get("options", {})
    if options.get("validator") != schema.validator(spec):  # termasuk validator kosong (collMod {})
        out.append(Problem("validator_mismatch", spec.name, "validator berbeda dari spec"))
    if (options.get("validationLevel"), options.get("validationAction")) != ("strict", "error"):
        out.append(Problem("validator_mismatch", spec.name, "validationLevel/Action bukan strict/error"))
    have = await collections.raw(spec).index_information()
    for ix in spec.indexes:
        got = have.get(ix.name)
        if got is None:
            out.append(Problem("index_missing", spec.name, ix.name))
            continue
        want = {
            "key": _norm_keys(ix.keys),
            "unique": ix.unique,
            "partial": dict(ix.partial) if ix.partial is not None else None,
            "ttl": ix.ttl_seconds,
        }
        actual = {
            "key": _norm_keys(got["key"]),
            "unique": bool(got.get("unique", False)),
            "partial": got.get("partialFilterExpression"),
            "ttl": got.get("expireAfterSeconds"),
        }
        if want != actual:
            out.append(Problem("index_mismatch", spec.name, ix.name))
    return out


async def verify(specs: Iterable[CollectionSpec] | None = None) -> list[Problem]:
    problems: list[Problem] = []
    for spec in _specs(specs):
        problems += await _verify_one(spec)
    return problems
