from decimal import Decimal

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from platform_data import money
from platform_data.money import Allocation, OpenItem
from pydantic import BaseModel, ConfigDict, ValidationError


class M(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    amount: money.Rupiah


class N(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    amount: money.NonNegRupiah
    pct: money.BasisPoints = 0


@pytest.mark.parametrize("bad", [1.0, Decimal("1"), True, "1"])
def test_rupiah_rejects_non_int(bad):
    with pytest.raises(ValidationError):
        M(amount=bad)


def test_rupiah_accepts_int_and_bounds():
    assert M(amount=-5).amount == -5
    assert N(amount=0, pct=10_000).pct == 10_000
    for kw in (
        {"amount": -1},
        {"amount": 1, "pct": 10_001},
        {"amount": 1, "pct": -1},
        {"amount": 1, "pct": True},
    ):
        with pytest.raises(ValidationError):
            N(**kw)


def test_apply_bp_half_up():
    assert money.apply_bp(1005, 5000) == 503 and money.apply_bp(1, 5000) == 1
    assert money.apply_bp(100_000, 1100) == 11_000 and money.apply_bp(-1005, 5000) == -503
    with pytest.raises(TypeError):
        money.apply_bp(10.0, 5000)
    with pytest.raises(TypeError):
        money.apply_bp(10, 50.0)
    with pytest.raises(TypeError):
        money.apply_bp(True, 5000)


def test_allocate_examples():
    items = [OpenItem("b2", "2027-02-10", "2027-02", 100), OpenItem("b1", "2027-01-10", "2027-01", 100)]
    assert money.allocate_oldest_first(150, items) == Allocation((("b1", 100), ("b2", 50)), 0)
    assert money.allocate_oldest_first(250, items).remainder == 50
    assert money.allocate_oldest_first(0, items) == Allocation((), 0)
    with pytest.raises(ValueError):
        money.allocate_oldest_first(-1, items)
    with pytest.raises(TypeError):
        money.allocate_oldest_first(1.5, items)
    skip = [OpenItem("z", "2027-01-01", "2027-01", 0), OpenItem("y", "2027-01-02", "2027-01", -5)]
    assert money.allocate_oldest_first(10, skip) == Allocation((), 10)


@settings(max_examples=300, deadline=None)
@given(st.integers(0, 10**9), st.lists(st.tuples(st.dates(), st.integers(1, 10**8)), max_size=12))
def test_allocate_properties(amount, raw):
    items = [OpenItem(f"i{n}", d.isoformat(), d.isoformat()[:7], o) for n, (d, o) in enumerate(raw)]
    a = money.allocate_oldest_first(amount, items)
    assert sum(x for _, x in a.lines) + a.remainder == amount and all(x > 0 for _, x in a.lines)
    order = [i.id for i in sorted(items, key=lambda i: (i.due_date, i.period, i.id))]
    assert [b for b, _ in a.lines] == order[: len(a.lines)]  # prefix tertua
    by = {i.id: i.outstanding for i in items}
    assert all(x == by[b] for b, x in a.lines[:-1]) and all(x <= by[b] for b, x in a.lines)
