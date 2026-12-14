from datetime import UTC, datetime

import pytest
from platform_data import bizdate


def test_period_boundary_wib():  # Review Focus 3
    jkt = "Asia/Jakarta"
    assert bizdate.period_of_instant(datetime(2027, 1, 31, 16, 30, tzinfo=UTC), jkt) == "2027-01"  # 23:30 WIB
    assert bizdate.period_of_instant(datetime(2027, 1, 31, 17, 30, tzinfo=UTC), jkt) == "2027-02"  # 00:30 WIB
    assert bizdate.period_of_instant(datetime(2026, 12, 31, 16, 30, tzinfo=UTC), jkt) == "2026-12"
    assert bizdate.period_of_instant(datetime(2027, 1, 31, 16, 30, tzinfo=UTC), "Asia/Makassar") == "2027-02"


def test_naive_rejected_and_today():
    with pytest.raises(ValueError):
        bizdate.local_date(datetime(2027, 1, 1))
    assert bizdate.estate_today({}, datetime(2027, 1, 31, 17, 30, tzinfo=UTC)) == "2027-02-01"
    assert (
        bizdate.estate_today({"timezone": "Asia/Makassar"}, datetime(2027, 1, 31, 16, 30, tzinfo=UTC))
        == "2027-02-01"
    )
    assert bizdate.now_utc().tzinfo is not None
    assert bizdate.now_utc().utcoffset().total_seconds() == 0
    with pytest.raises(ValueError):
        bizdate.estate_today({}, datetime(2027, 1, 1))


def test_due_date_for():
    assert bizdate.due_date_for("2027-02", {"due_day": 10}) == "2027-02-10"
    assert bizdate.due_date_for("2027-02", {}) == "2027-02-10"
    assert bizdate.due_date_for("2027-02", {"due_day": 28}) == "2027-02-28"
    with pytest.raises(ValueError):
        bizdate.due_date_for("2027-02", {"due_day": 29})
    with pytest.raises(ValueError):
        bizdate.due_date_for("2027-02", {"due_day": 0})
    with pytest.raises(ValueError):
        bizdate.due_date_for("2027-2", {})
    with pytest.raises(ValueError):
        bizdate.period_of("2027-2-1")


def test_period_of():
    assert bizdate.period_of("2027-02-01") == "2027-02"
    for bad in ("2027-02-30", "2027-13-01", "27-02-01", "2027-02-01x"):
        with pytest.raises(ValueError):
            bizdate.period_of(bad)


def test_next_period():
    assert bizdate.next_period("2026-12") == "2027-01"
    assert bizdate.next_period("2026-01") == "2026-02"
    assert bizdate.next_period("2026-11") == "2026-12"
    assert bizdate.next_period("0999-12") == "1000-01"
    for bad in ("2026-13", "2026-00", "2026-1", "26-01", "2026-01-01", None):
        with pytest.raises(ValueError):
            bizdate.next_period(bad)
