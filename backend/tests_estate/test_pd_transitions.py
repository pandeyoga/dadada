"""Transisi CAS: riwayat 20, catatan pd_state_transitions, satu pemenang pada konkurensi."""

import asyncio

import pytest
from platform_data import collections, errors, specs, transitions, tx
from platform_data.testing.specs import ProbeModel


async def move(repo, id_, src, dst, *, version, set_fields=None):
    return await tx.run_in_transaction(
        lambda s: transitions.transition(
            repo,
            id_,
            field="status",
            from_states=[src],
            to_state=dst,
            expected_version=version,
            set_fields=set_fields,
            session=s,
        )
    )


async def new_probe(repo):
    return await tx.run_in_transaction(lambda s: repo.insert(ProbeModel(name="p"), session=s))


async def test_legal_transition(probe_repo):
    d = await new_probe(probe_repo)
    out = await tx.run_in_transaction(
        lambda s: transitions.transition(
            probe_repo,
            d["id"],
            field="status",
            from_states=["draft"],
            to_state="open",
            expected_version=1,
            reason="uji",
            session=s,
        )
    )
    assert out["status"] == "open" and out["version"] == 2 and out["history"][-1]["to_state"] == "open"
    assert "_id" not in out
    log = await collections.raw(specs.STATE_TRANSITIONS).find_one({"entity_id": d["id"]}, {"_id": 0})
    assert log["from_state"] == "draft" and log["version"] == 2 and log["actor"]["id"] == "u-a"
    assert log["reason"] == "uji" and log["collection"] == probe_repo.spec.name


async def test_illegal_transition_before_db(probe_repo):
    d = await new_probe(probe_repo)
    with pytest.raises(errors.IllegalTransition):
        await move(probe_repo, d["id"], "open", "draft", version=1)
    assert await collections.raw(specs.STATE_TRANSITIONS).count_documents({"entity_id": d["id"]}) == 0


async def test_illegal_checked_without_session(probe_repo):
    with pytest.raises(errors.IllegalTransition):
        await transitions.transition(
            probe_repo,
            "x",
            field="status",
            from_states=["open"],
            to_state="draft",
            expected_version=1,
            session=None,
        )


async def test_requires_transaction(probe_repo):
    d = await new_probe(probe_repo)
    with pytest.raises(errors.TxRequired):
        await transitions.transition(
            probe_repo,
            d["id"],
            field="status",
            from_states=["draft"],
            to_state="open",
            expected_version=1,
            session=None,
        )


async def test_conflict_and_not_found(probe_repo):
    d = await new_probe(probe_repo)
    with pytest.raises(errors.StateConflict):
        await move(probe_repo, d["id"], "draft", "open", version=7)
    with pytest.raises(errors.StateConflict):
        await move(probe_repo, d["id"], "open", "closed", version=1)
    with pytest.raises(errors.NotFound):
        await move(probe_repo, "nope", "draft", "open", version=1)
    with pytest.raises(ValueError):
        await tx.run_in_transaction(
            lambda s: transitions.transition(
                probe_repo,
                d["id"],
                field="note",
                from_states=["draft"],
                to_state="open",
                expected_version=1,
                session=s,
            )
        )


async def test_concurrent_transitions_one_wins(probe_repo):
    d = await new_probe(probe_repo)
    res = await asyncio.gather(
        *[move(probe_repo, d["id"], "draft", "open", version=1) for _ in range(5)], return_exceptions=True
    )
    assert sum(isinstance(r, dict) for r in res) == 1
    assert sum(isinstance(r, errors.StateConflict) for r in res) == 4
    assert await collections.raw(specs.STATE_TRANSITIONS).count_documents({"entity_id": d["id"]}) == 1


async def test_history_capped_at_20(probe_repo):
    d = await new_probe(probe_repo)
    v, state = 1, "draft"
    for _ in range(25):
        nxt = "open" if state != "open" else "closed"
        v = (await move(probe_repo, d["id"], state, nxt, version=v))["version"]
        state = nxt
    doc = await probe_repo.get(d["id"])
    assert len(doc["history"]) == 20 and doc["version"] == 26
    assert await collections.raw(specs.STATE_TRANSITIONS).count_documents({"entity_id": d["id"]}) == 25


async def test_set_fields_validated_and_applied(probe_repo):
    d = await new_probe(probe_repo)
    for bad in ({"status": "x"}, {"amount": 1.5}, {"updated_at": 1}):
        with pytest.raises(ValueError):
            await move(probe_repo, d["id"], "draft", "open", version=1, set_fields=bad)
    out = await move(probe_repo, d["id"], "draft", "open", version=1, set_fields={"amount": 5, "note": "n"})
    assert out["amount"] == 5 and out["note"] == "n"


async def test_stored_doc_matches_validator_shape(probe_repo):
    from platform_data import schema

    d = await new_probe(probe_repo)
    await move(probe_repo, d["id"], "draft", "open", version=1)
    log = await collections.raw(specs.STATE_TRANSITIONS).find_one({"entity_id": d["id"]}, {"_id": 0})
    specs.StateTransition.model_validate(log)
    assert set(log) <= set(schema.bson_schema(specs.STATE_TRANSITIONS)["properties"])
