"""Satu-satunya pintu ke Mongo untuk platform_data. `db` diimpor malas agar registry/gerbang
bisa diimpor tanpa env Mongo."""

from __future__ import annotations

from datetime import UTC
from typing import Any

from bson.codec_options import CodecOptions

UTC_CODEC: CodecOptions = CodecOptions(tz_aware=True, tzinfo=UTC)


def client() -> Any:
    from db import client as _client

    return _client


def database() -> Any:
    from db import db as _db

    return _db.with_options(codec_options=UTC_CODEC)


def raw(spec: Any) -> Any:
    """Koleksi mentah milik `spec` (objek ber-atribut .name)."""
    return database()[spec.name]
