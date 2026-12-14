"""Login pertama bersamaan di perangkat yang sama (tinjauan akhir F2, Minor 4): yang kalah balapan sisip
perangkat membaca pemenangnya, bukan 409 `duplicate`."""

from __future__ import annotations

import asyncio
import secrets

import pytest
from db import ORG_ID as ORG
from estate.adapters import identity
from estate.identity import auth_service
from estate.identity.household_models import DEVICES
from platform_data import collections

pytestmark = pytest.mark.usefixtures("schema")


def _device() -> auth_service.DeviceIn:
    return auth_service.DeviceIn(device_id=secrets.token_hex(16), platform="web", name="Peramban Uji")


async def _new_login() -> identity.LoginRef:
    phone = f"+62856{secrets.randbelow(10**8):08d}"
    return await identity.ensure_login_for_invite(ORG, phone, "Warga Balapan")


async def _active(ref: identity.LoginRef, device: auth_service.DeviceIn) -> list[dict]:
    flt = {"org_id": ORG, "portal_user_id": ref.portal_user_id, "device_id": device.device_id}
    flt["status"] = "active"
    return await collections.raw(DEVICES).find(flt, {"_id": 0}).to_list(length=10)


class _StaleFirstRead:
    """Repo perangkat yang bacaan pertamanya tidak melihat perangkat aktif: snapshot transaksi yang kalah
    diambil sebelum pemenang commit, lalu sisipnya menabrak `uq_devices_user_device`."""

    def __init__(self, inner, reads: list[int]):
        self._inner, self._reads = inner, reads

    def __getattr__(self, name):
        return getattr(self._inner, name)

    async def find(self, *args, **kwargs):
        self._reads.append(1)
        if len(self._reads) == 1:
            return []
        return await self._inner.find(*args, **kwargs)


async def test_first_login_loser_reads_winner_instead_of_duplicate(world, monkeypatch):
    ref, device = await _new_login(), _device()
    winner = await auth_service.login(ORG, ref, device)
    reads: list[int] = []
    real = auth_service._devices
    monkeypatch.setattr(auth_service, "_devices", lambda org, pu=None: _StaleFirstRead(real(org, pu), reads))

    loser = await auth_service.login(ORG, ref, device)
    assert len(reads) == 2  # percobaan kedua membaca ulang
    assert loser.device_doc_id == winner.device_doc_id
    (dev,) = await _active(ref, device)
    assert dev["id"] == winner.device_doc_id
    refreshed = await auth_service.refresh(ORG, loser.refresh_token)  # sesi yang dijawab terakhir berlaku
    assert refreshed.device_doc_id == winner.device_doc_id


async def test_parallel_first_logins_same_device_all_succeed(world):
    ref, device = await _new_login(), _device()
    outs = await asyncio.gather(*[auth_service.login(ORG, ref, device) for _ in range(3)])
    assert len({o.device_doc_id for o in outs}) == 1
    assert len(await _active(ref, device)) == 1
