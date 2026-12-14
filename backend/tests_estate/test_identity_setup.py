"""Koleksi A: cakupan, operator, ketentuan, buku, penugasan staf, aktivasi kawasan (Task 4)."""

from __future__ import annotations

import asyncio
import secrets
from dataclasses import replace
from types import SimpleNamespace

import pymongo.errors
import pytest
import pytest_asyncio
from estate.identity import queries, service, setup_service
from estate.identity.models import EscalationContact, Estate, EstatePatch
from platform_data import collections, crypto, errors, registry, schema, tx
from platform_data.repo import Ctx
from platform_data.schema import ActorRef

pytestmark = pytest.mark.usefixtures("schema")

STAFF = ActorRef(type="staff", id="u-uji")
NUMBER = "1234567890"


def _ctx(org: str) -> Ctx:
    return Ctx(org_id=org, actor=STAFF)


async def _run(fn):
    return await tx.run_in_transaction(fn)


@pytest_asyncio.fixture
async def setup_world():
    """Org baru: proyek legacy + 2 cluster + estate `setup` + 1 staf org + 1 staf org lain."""
    from core_utils import new_id
    from db import db

    org = f"org-setup-{secrets.token_hex(4)}"
    other = f"org-other-{secrets.token_hex(4)}"
    project = new_id()
    c1, c2, staff_user, foreign_user = new_id(), new_id(), new_id(), new_id()

    await db.projects.insert_one({"id": project, "org_id": org, "name": "P", "code": "P1"})
    for cid in (c1, c2):
        await db.clusters.insert_one({"id": cid, "org_id": org, "project_id": project, "code": cid[:4]})
    await db.users.insert_one(
        {"id": staff_user, "org_id": org, "role": "admin", "is_active": True, "email": f"{staff_user}@x"}
    )
    await db.users.insert_one(
        {
            "id": foreign_user,
            "org_id": other,
            "role": "admin",
            "is_active": True,
            "email": f"{foreign_user}@x",
        }
    )
    ctx = _ctx(org)
    data = Estate(
        project_id=project, code=f"S-{secrets.token_hex(3).upper()}", name="Kawasan S", kind="perumahan"
    )
    estate = await _run(lambda s: service.create_estate(ctx, data, session=s))
    try:
        yield SimpleNamespace(
            ctx=ctx,
            org=org,
            other=other,
            project=project,
            c1=c1,
            c2=c2,
            eid=estate["id"],
            staff_user=staff_user,
            foreign_user=foreign_user,
        )
    finally:
        await db.projects.delete_many({"id": project})
        await db.clusters.delete_many({"id": {"$in": [c1, c2]}})
        await db.users.delete_many({"id": {"$in": [staff_user, foreign_user]}})


def _operator_in(name: str | None = None, pkp: bool = True, with_bank: bool = False):
    return setup_service.OperatorIn(
        kind="badan_pengelola",
        legal_name=name or f"PT Operator {secrets.token_hex(3)}",
        tax_profile=setup_service.TaxProfileIn(is_pkp=pkp, pkp_since="2024-01-01" if pkp else None),
        bank_accounts=(
            [
                setup_service.BankAccountIn(
                    bank_code="BCA", number=NUMBER, holder_name="PT Operator", purpose="collection"
                )
            ]
            if with_bank
            else []
        ),
    )


async def _operator(w, **kw):
    data = _operator_in(**kw)
    return await _run(lambda s: setup_service.create_operator(w.ctx, data, session=s))


async def _book(w, op, code="IPL-1", tax=None):
    return await _run(lambda s: setup_service.create_book(w.ctx, w.eid, op["id"], code, tax, session=s))


async def _term(w, op, book, **over):
    data = setup_service.TermIn(
        operator_id=op["id"],
        book_id=book["id"],
        valid_from="2026-01-01",
        scope_services=["ipl"],
        basis_doc=setup_service.BasisDoc(type="sk", ref="SK-01/2026"),
        **over,
    )
    return await _run(lambda s: setup_service.create_term(w.ctx, w.eid, data, session=s))


async def _patch(w, **fields):
    est = await queries.get_estate(w.ctx, w.eid)
    return await _run(
        lambda s: service.patch_estate(w.ctx, w.eid, EstatePatch(**fields), est["version"], session=s)
    )


CONTACT = EscalationContact(
    id="c1", name="Piket", phone_e164="+628123456789", kind="on_call_manager", order=0
)


async def _complete(w, skip: str | None = None):
    op = await _operator(w)
    if skip != "book":
        book = await _book(w, op)
        if skip != "term":
            await _term(w, op, book)
    if skip != "go_live_period":
        await _patch(w, go_live_period="2026-02")
    if skip != "escalation_contact":
        await _patch(w, escalation_contacts=[CONTACT])


@pytest.mark.parametrize(
    "spec_name",
    [
        "estate_scopes",
        "estate_scope_locks",
        "estate_operators",
        "operator_terms",
        "ledger_books",
        "estate_staff_assignments",
    ],
)
async def test_validator_rejects_stray_field(spec_name):
    spec = schema.get(spec_name)
    with pytest.raises(pymongo.errors.WriteError):
        await collections.raw(spec).insert_one({"x": 1})


async def test_scope_same_cluster_twice_conflicts(setup_world):
    w = setup_world
    await _run(lambda s: setup_service.create_scope(w.ctx, w.eid, w.c1, session=s))
    with pytest.raises(errors.Duplicate):  # cluster sama: indeks unik parsial
        await _run(lambda s: setup_service.create_scope(w.ctx, w.eid, w.c1, session=s))


async def test_whole_project_vs_cluster_conflict(setup_world):
    w = setup_world
    first = await _run(lambda s: setup_service.create_scope(w.ctx, w.eid, w.c1, session=s))
    with pytest.raises(errors.ScopeConflict):
        await _run(lambda s: setup_service.create_scope(w.ctx, w.eid, None, session=s))
    ended = await _run(
        lambda s: setup_service.end_scope(w.ctx, w.eid, first["id"], first["version"], session=s)
    )
    assert ended["status"] == "ended" and ended["valid_to"] is not None
    whole = await _run(lambda s: setup_service.create_scope(w.ctx, w.eid, None, session=s))
    assert whole["cluster_key"] == "*" and whole["cluster_id"] is None
    with pytest.raises(errors.ScopeConflict):
        await _run(lambda s: setup_service.create_scope(w.ctx, w.eid, w.c2, session=s))


@pytest.mark.concurrency("identity.create_scope")
async def test_concurrent_scope_writes_one_wins(setup_world):
    w = setup_world
    # Dua cluster berbeda boleh sah bersamaan, jadi pemenang tunggal hanya pasti untuk target yang
    # saling meniadakan: proyek utuh vs satu cluster yang sama.
    targets = [None, w.c1, None, w.c1, None, w.c1]
    results = await asyncio.gather(
        *[_run(lambda s, c=c: setup_service.create_scope(w.ctx, w.eid, c, session=s)) for c in targets],
        return_exceptions=True,
    )
    ok = [r for r in results if isinstance(r, dict)]
    bad = [r for r in results if not isinstance(r, dict)]
    assert len(ok) == 1, results
    allowed = (errors.StateConflict, errors.Duplicate, errors.ScopeConflict)
    assert all(isinstance(b, allowed) for b in bad), bad
    active = await queries.list_scopes(w.ctx, w.eid, status="active")
    assert len(active) == 1 and active[0]["id"] == ok[0]["id"]


async def test_scope_for_unknown_cluster_404(setup_world):
    w = setup_world
    with pytest.raises(errors.NotFound):
        await _run(lambda s: setup_service.create_scope(w.ctx, w.eid, "tidak-ada", session=s))


async def test_scope_publishes_scope_created_event(setup_world):
    from platform_data import outbox, specs

    w = setup_world
    sc = await _run(lambda s: setup_service.create_scope(w.ctx, w.eid, None, session=s))
    key = outbox.stored_dedup_key(w.org, f"scope.created:{sc['id']}")
    ev = await collections.raw(specs.OUTBOX_EVENTS).find_one({"dedup_key": key})
    assert ev is not None and ev["topic"] == "scope.created"


async def test_bank_account_stored_encrypted(setup_world):
    w = setup_world
    op = await _operator(w, with_bank=True)
    raw = await collections.raw(schema.get("estate_operators")).find_one({"id": op["id"]})
    assert NUMBER not in str(raw)
    acct = raw["bank_accounts"][0]
    assert acct["number_masked"] == "•••• 7890"
    assert crypto.decrypt(acct["number_enc"]) == NUMBER
    added = await _run(
        lambda s: setup_service.add_bank_account(
            w.ctx,
            op["id"],
            setup_service.BankAccountIn(
                bank_code="BNI", number="9988776655", holder_name="PT O", purpose="expense"
            ),
            op["version"],
            session=s,
        )
    )
    assert len(added["bank_accounts"]) == 2 and "9988776655" not in str(added)
    assert added["bank_accounts"][1]["number_masked"] == "•••• 6655"


async def test_operator_legal_name_unique(setup_world):
    w = setup_world
    await _operator(w, name="PT Kembar")
    with pytest.raises(errors.Duplicate):
        await _operator(w, name="PT Kembar")
    # kunci (org_id, legal_name): kind berbeda tetap bentrok, kind sama dengan nama lain boleh (R8)
    await _operator(w, name="PT Lain")


async def test_book_defaults_from_operator_pkp(setup_world):
    w = setup_world
    pkp = await _operator(w, pkp=True)
    non = await _operator(w, pkp=False)
    b1 = await _book(w, pkp, "PKP-1")
    b2 = await _book(w, non, "NON-1")
    assert b1["tax_settings"]["ppn_rate_bp"] == 1200 and b1["tax_settings"]["is_pkp"] is True
    assert b2["tax_settings"]["ppn_rate_bp"] == 0 and b2["tax_settings"]["is_pkp"] is False
    assert b1["tax_settings"]["price_includes_ppn"] is False
    assert b1["tax_settings"]["dpp_method"] == "nilai_lain_11_12"
    assert len(b1["tax_settings"]["effective_from"]) == 7  # periode berjalan, go_live belum ada
    await _patch(w, go_live_period="2026-03")
    b3 = await _book(w, pkp, "PKP-2")
    assert b3["tax_settings"]["effective_from"] == "2026-03"
    with pytest.raises(errors.Duplicate):
        await _book(w, pkp, "PKP-2")


async def test_one_active_term_per_estate(setup_world):
    w = setup_world
    op = await _operator(w)
    book = await _book(w, op)
    await _term(w, op, book)
    with pytest.raises(errors.Duplicate):
        await _term(w, op, book)


async def test_term_rejects_book_of_other_operator(setup_world):
    w = setup_world
    op, op2 = await _operator(w), await _operator(w)
    book = await _book(w, op)
    with pytest.raises(errors.InvalidRequest):
        await _term(w, op2, book)


async def _put(w, items):
    return await _run(lambda s: setup_service.put_staff(w.ctx, w.eid, items, session=s))


async def test_put_staff_replaces_set(setup_world):
    from core_utils import new_id
    from db import db

    w = setup_world
    second = new_id()
    await db.users.insert_one({"id": second, "org_id": w.org, "role": "admin", "is_active": True})
    try:
        A = setup_service.AssignmentIn
        r1 = await _put(w, [A(user_id=w.staff_user, roles=["satpam"])])
        assert [d["user_id"] for d in r1] == [w.staff_user]
        r2 = await _put(
            w,
            [
                A(user_id=second, roles=["pengelola_admin", "pengelola_finance"]),
                A(user_id=w.staff_user, roles=["satpam", "teknisi_kawasan"]),
            ],
        )
        assert {d["user_id"] for d in r2} == {w.staff_user, second}
        r3 = await _put(w, [A(user_id=second, roles=["pengelola_admin"])])
        assert [d["user_id"] for d in r3] == [second] and r3[0]["roles"] == ["pengelola_admin"]
        rows = await queries.list_staff(w.ctx, w.eid)
        by_user = {d["user_id"]: d for d in rows}
        assert by_user[w.staff_user]["status"] == "ended"
        assert by_user[second]["status"] == "active"
        # pulih: user lama masuk lagi -> baris aktif baru
        r4 = await _put(w, [A(user_id=w.staff_user, roles=["satpam"])])
        assert [d["user_id"] for d in r4] == [w.staff_user]
        assert (await _put(w, [])) == []
    finally:
        await db.users.delete_many({"id": second})


async def test_put_staff_rejects_foreign_user(setup_world):
    w = setup_world
    A = setup_service.AssignmentIn
    with pytest.raises(errors.NotFound):
        await _put(
            w, [A(user_id=w.staff_user, roles=["satpam"]), A(user_id=w.foreign_user, roles=["satpam"])]
        )
    assert await queries.list_staff(w.ctx, w.eid) == []  # satu transaksi: yang sah pun tidak tertulis


@pytest.mark.parametrize("missing", ["term", "book", "go_live_period", "escalation_contact"])
async def test_activate_refuses_incomplete(setup_world, missing):
    w = setup_world
    await _complete(w, skip=missing)
    est = await queries.get_estate(w.ctx, w.eid)
    with pytest.raises(errors.InvalidRequest) as ei:
        await _run(lambda s: service.activate_estate(w.ctx, w.eid, est["version"], session=s))
    assert missing in ei.value.extra["missing"]
    assert ei.value.detail.startswith("Setup belum lengkap")
    st = await setup_service.setup_status(w.ctx, w.eid)
    assert st.can_activate is False and missing in st.missing


async def test_activate_complete_then_go_live_locked(setup_world):
    w = setup_world
    await _complete(w)
    st = await setup_service.setup_status(w.ctx, w.eid)
    assert st.can_activate and st.missing == [] and st.has_book and st.has_operator_term
    assert st.has_go_live_period and st.has_escalation_contact and st.has_scope is False
    est = await queries.get_estate(w.ctx, w.eid)
    done = await _run(lambda s: service.activate_estate(w.ctx, w.eid, est["version"], session=s))
    assert done["status"] == "active"
    with pytest.raises(errors.InvalidRequest):
        await _patch(w, go_live_period="2026-05")
    # field lain tetap boleh di-patch
    assert (await _patch(w, name="Nama Baru"))["name"] == "Nama Baru"


async def test_estate_scoped_repo_isolation_other_org(setup_world):
    """Org lain tidak melihat cakupan/buku kawasan ini."""
    w = setup_world
    await _run(lambda s: setup_service.create_scope(w.ctx, w.eid, None, session=s))
    foreign = replace(w.ctx, org_id=w.other)
    assert await queries.list_scopes(foreign, w.eid) == []
    assert registry.load_all()  # registry memuat spec baru tanpa galat


async def test_concurrent_mixed_scopes_never_overlap(setup_world):
    """Campur proyek utuh dan dua cluster: hasil sah hanya satu proyek utuh, atau cluster-cluster saja."""
    w = setup_world
    targets = [None, w.c1, w.c2, None, w.c1, w.c2]
    results = await asyncio.gather(
        *[_run(lambda s, c=c: setup_service.create_scope(w.ctx, w.eid, c, session=s)) for c in targets],
        return_exceptions=True,
    )
    allowed = (errors.StateConflict, errors.Duplicate, errors.ScopeConflict)
    assert all(isinstance(r, (dict, *allowed)) for r in results), results
    keys = sorted(a["cluster_key"] for a in await queries.list_scopes(w.ctx, w.eid, status="active"))
    assert keys == ["*"] or ("*" not in keys and keys == sorted({w.c1, w.c2} & set(keys)) and keys)


async def test_active_estate_keeps_escalation_contact(setup_world):
    w = setup_world
    await _complete(w)
    est = await queries.get_estate(w.ctx, w.eid)
    await _run(lambda s: service.activate_estate(w.ctx, w.eid, est["version"], session=s))
    with pytest.raises(errors.InvalidRequest):
        await _patch(w, escalation_contacts=[])
    stored = await queries.get_estate(w.ctx, w.eid)
    assert [c["id"] for c in stored["escalation_contacts"]] == ["c1"]
    other = EscalationContact(
        id="c2", name="Lain", phone_e164="+628111222333", kind="estate_emergency", order=1
    )
    done = await _patch(w, escalation_contacts=[other])
    assert [c["id"] for c in done["escalation_contacts"]] == ["c2"]
