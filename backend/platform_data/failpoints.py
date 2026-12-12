"""Failpoint kode: titik gagal buatan untuk uji. Mati total kecuali env PD_TEST_FAILPOINTS == "1"."""

from __future__ import annotations

import os

from platform_data.errors import FailpointError

_ACTIVE: set[str] = set()


def hit(name: str) -> None:
    if os.environ.get("PD_TEST_FAILPOINTS") == "1" and name in _ACTIVE:
        raise FailpointError(name)
