"""Transaksi Mongo dengan retry transien (with_transaction) dan deteksi replica set."""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from typing import Any, TypeVar

from pymongo import ReadPreference
from pymongo.read_concern import ReadConcern
from pymongo.write_concern import WriteConcern

from platform_data import collections
from platform_data.errors import ReplicaSetRequired

T = TypeVar("T")
log = logging.getLogger("platform_data.tx")

_AVAILABLE: bool = False
_DETECTED_LOGGED = False
_ON_COMMIT: dict[int, list[Callable[[], None]]] = {}


async def detect() -> bool:
    """True bila node adalah primary replica set (hello: setName + isWritablePrimary)."""
    global _AVAILABLE, _DETECTED_LOGGED
    try:
        hello = await collections.client().admin.command("hello")
        _AVAILABLE = bool(hello.get("setName") and hello.get("isWritablePrimary"))
    except Exception:  # noqa: BLE001 - deteksi tak boleh menjatuhkan startup
        log.exception("deteksi replica set gagal")
        _AVAILABLE = False
    if not _DETECTED_LOGGED:
        _DETECTED_LOGGED = True
        log.info("replica set tersedia: %s", _AVAILABLE)
    return _AVAILABLE


def available() -> bool:
    return _AVAILABLE


def on_commit(session: Any, fn: Callable[[], None]) -> None:
    """Jalankan `fn` setelah commit sukses saja (dibuang bila transaksi gagal)."""
    _ON_COMMIT.setdefault(id(session), []).append(fn)


async def run_in_transaction(fn: Callable[[Any], Awaitable[T]]) -> T:
    if not available():
        raise ReplicaSetRequired()
    async with await collections.client().start_session() as s:
        key = id(s)

        async def attempt(sess: Any) -> T:
            _ON_COMMIT.pop(key, None)  # retry memakai sesi yang sama: buang callback percobaan yang batal
            return await fn(sess)

        try:
            result = await s.with_transaction(
                attempt,
                read_concern=ReadConcern("snapshot"),
                write_concern=WriteConcern("majority"),
                read_preference=ReadPreference.PRIMARY,
            )
            callbacks = _ON_COMMIT.get(key, [])
            _ON_COMMIT.pop(key, None)
            for cb in callbacks:
                try:
                    cb()
                except Exception:  # noqa: BLE001
                    log.exception("callback on_commit gagal")
            return result
        finally:
            _ON_COMMIT.pop(key, None)
