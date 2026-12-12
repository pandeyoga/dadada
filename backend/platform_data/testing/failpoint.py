"""Failpoint uji: failpoint kode (platform_data.failpoints) dan failCommand sisi server."""

from __future__ import annotations

from collections.abc import AsyncIterator, Iterator, Sequence
from contextlib import asynccontextmanager, contextmanager

from platform_data import collections, failpoints


@contextmanager
def failpoint(name: str) -> Iterator[None]:
    failpoints._ACTIVE.add(name)
    try:
        yield
    finally:
        failpoints._ACTIVE.discard(name)


@asynccontextmanager
async def fail_command(
    commands: list[str], *, error_code: int, labels: Sequence[str] = (), times: int = 1, skip: int = 0
) -> AsyncIterator[None]:
    admin = collections.client().admin
    mode = {"skip": skip} if skip > 0 else {"times": times}
    await admin.command(
        {
            "configureFailPoint": "failCommand",
            "mode": mode,
            "data": {"failCommands": commands, "errorCode": error_code, "errorLabels": list(labels)},
        }
    )
    try:
        yield
    finally:
        await admin.command({"configureFailPoint": "failCommand", "mode": "off"})
