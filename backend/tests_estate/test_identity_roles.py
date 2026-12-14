"""Batas izin per peran (murni, tanpa DB)."""

from __future__ import annotations

import pytest
from estate.identity.roles import (
    INVITABLE_ROLES,
    OWNER_ROLES,
    PERMISSIONS,
    TIME_BOUND_ROLES,
    can_manage,
    role_bounds,
)
from hypothesis import given
from hypothesis import strategies as st

ROLES = ["owner", "co_owner", "adult_member", "minor", "tenant_lead", "tenant_member", "helper"]


def _b(role, resides=True, bt="owner"):
    return role_bounds(role, resides=resides, bill_to_type=bt)


def test_constants():
    assert PERMISSIONS == ("bills.view", "bills.pay", "members.manage", "guests.invite", "sos.send")
    assert OWNER_ROLES == {"owner", "co_owner"}
    assert INVITABLE_ROLES == {"co_owner", "adult_member", "tenant_lead", "tenant_member", "helper"}
    assert TIME_BOUND_ROLES == {"tenant_lead", "tenant_member", "helper"}


def test_bounds_table():
    for role in ("owner", "co_owner"):
        assert _b(role, True, "owner") == set(PERMISSIONS)
        # tagihan ke penyewa: pemilik tidak melihat/membayar tagihan
        assert _b(role, True, "tenant") == {"members.manage", "guests.invite", "sos.send"}
        # tidak tinggal: tanpa guests.invite
        assert _b(role, False, "owner") == {"bills.view", "bills.pay", "members.manage", "sos.send"}
        assert _b(role, False, "tenant") == {"members.manage", "sos.send"}
    for bt in ("owner", "tenant"):
        assert _b("adult_member", True, bt) == {"bills.view", "guests.invite", "sos.send"}
        assert _b("minor", True, bt) == {"sos.send"}
        assert _b("tenant_member", True, bt) == {"guests.invite", "sos.send"}
        assert _b("helper", True, bt) == {"sos.send"}
    assert _b("tenant_lead", True, "tenant") == set(PERMISSIONS)
    assert _b("tenant_lead", True, "owner") == {"members.manage", "guests.invite", "sos.send"}


def test_unknown_role_has_no_permissions():
    assert _b("hacker") == frozenset()


@given(role=st.sampled_from(ROLES), resides=st.booleans(), bt=st.sampled_from(["owner", "tenant"]))
def test_bounds_subset_of_permissions(role, resides, bt):
    assert role_bounds(role, resides=resides, bill_to_type=bt) <= set(PERMISSIONS)


@pytest.mark.parametrize("actor", ROLES)
@pytest.mark.parametrize("target", ROLES)
def test_can_manage(actor, target):
    if actor in OWNER_ROLES:
        expected = target != "owner"
    elif actor == "tenant_lead":
        expected = target in {"tenant_member", "helper"}
    else:
        expected = False
    assert can_manage(actor, target) is expected
