"""Enkripsi field (Fernet) dan masking. Kunci dari env `ESTATE_FIELD_KEY`, dibaca tiap panggilan."""

from __future__ import annotations

import os

from cryptography.fernet import Fernet, InvalidToken

from platform_data import errors

ENV = "ESTATE_FIELD_KEY"


def _fernet() -> Fernet:
    raw = os.environ.get(ENV, "")
    try:
        return Fernet(raw.encode("ascii"))
    except (ValueError, TypeError, UnicodeEncodeError):
        raise errors.ConfigMissing(ENV) from None


def key_configured() -> bool:
    try:
        _fernet()
    except errors.ConfigMissing:
        return False
    return True


def encrypt(plain: str) -> str:
    return _fernet().encrypt(plain.encode("utf-8")).decode("ascii")


def decrypt(token: str) -> str:
    try:
        return _fernet().decrypt(token.encode("ascii")).decode("utf-8")
    except (InvalidToken, ValueError):
        raise errors.ConfigMissing(ENV) from None


def mask_tail(value: str, keep: int = 4) -> str:
    """`1234567890` -> `•••• 7890`."""
    return f"•••• {value[-keep:]}" if keep > 0 else "••••"


def mask_phone(e164: str) -> str:
    """`+6281234567890` -> `+62812****7890` (3 digit pertama setelah +62, 4 terakhir)."""
    if not e164.startswith("+62") or len(e164) < 3 + 8:
        return mask_tail(e164)
    return f"{e164[:6]}****{e164[-4:]}"
