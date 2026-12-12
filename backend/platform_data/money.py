"""Uang: int rupiah, persen dalam basis poin, pembulatan ROUND_HALF_UP, alokasi tertua-dulu."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from typing import Annotated

from pydantic import AfterValidator, Field, Strict


def _not_bool(v: int) -> int:
    if isinstance(v, bool):
        raise ValueError("bool bukan rupiah")
    return v


Rupiah = Annotated[int, Strict(), AfterValidator(_not_bool)]
NonNegRupiah = Annotated[Rupiah, Field(ge=0)]
BasisPoints = Annotated[int, Strict(), Field(ge=0, le=10_000), AfterValidator(_not_bool)]


def _require_int(v: object, name: str) -> int:
    if isinstance(v, bool) or not isinstance(v, int):
        raise TypeError(f"{name} harus int, bukan {type(v).__name__}")
    return v


def apply_bp(amount: int, bp: int) -> int:
    """amount * bp / 10000, dibulatkan ROUND_HALF_UP (setengah menjauhi nol)."""
    _require_int(amount, "amount")
    _require_int(bp, "bp")
    return int((Decimal(amount) * bp / 10_000).quantize(Decimal(1), rounding=ROUND_HALF_UP))


@dataclass(frozen=True)
class OpenItem:
    id: str
    due_date: str
    period: str
    outstanding: int


@dataclass(frozen=True)
class Allocation:
    lines: tuple[tuple[str, int], ...]
    remainder: int


def allocate_oldest_first(amount: int, items: Sequence[OpenItem]) -> Allocation:
    _require_int(amount, "amount")
    if amount < 0:
        raise ValueError("amount tidak boleh negatif")
    left = amount
    lines: list[tuple[str, int]] = []
    for it in sorted(items, key=lambda i: (i.due_date, i.period, i.id)):
        if left == 0:
            break
        if it.outstanding <= 0:
            continue
        take = min(left, it.outstanding)
        lines.append((it.id, take))
        left -= take
    return Allocation(tuple(lines), left)
