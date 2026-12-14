import dataclasses
import secrets
from datetime import date, datetime, time, timedelta
from typing import Any, Literal

import pytest
from platform_data import bizdate, collections, errors, registry, schema, specs
from platform_data.schema import ActorRef, CollectionSpec, IndexSpec
from platform_data.testing.specs import ProbeModel, probe_spec, temp_spec
from pydantic import BaseModel, ConfigDict, Field
from pymongo.errors import WriteError

PD_NAMES = {
    "pd_idempotency_keys",
    "pd_outbox_events",
    "pd_event_consumptions",
    "pd_state_transitions",
    "pd_doc_counters",
    "pd_dq_findings",
    "pd_migration_runs",
    "pd_rate_counters",
    "pd_instance_flags",
}


class AllowExtra(ProbeModel):
    model_config = ConfigDict(extra="allow", strict=True)


class NotStrict(ProbeModel):
    model_config = ConfigDict(extra="forbid", strict=False)


class DefinesVersion(ProbeModel):
    version: int = 1


class DefinesHistory(ProbeModel):
    history: list[str] = []


class HasDateField(ProbeModel):
    d: date


class HasTimeField(ProbeModel):
    t: time


class HasDuration(ProbeModel):
    span: timedelta


class _Opaque:
    pass


class HasArbitrary(ProbeModel):
    model_config = ConfigDict(extra="forbid", strict=True, arbitrary_types_allowed=True)
    blob: _Opaque | None = None


class HasUnion(ProbeModel):
    v: int | str = 0


class _Loose(BaseModel):
    model_config = ConfigDict(extra="allow")
    a: int


class HasLooseNested(ProbeModel):
    loose: _Loose


class _Inner(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    k: Literal["x", "y"]
    when: datetime | None = None


class Wide(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    name: str = Field(min_length=2, max_length=5, pattern=r"^[a-z]+$")
    pos: int = Field(default=1, gt=0, le=9)
    ratio: float = 0.0
    flag: bool = False
    one: Literal["only"] = "only"
    kind: Literal["a", "b"] | None = None
    blob: dict[str, Any] = {}
    counts: dict[str, int] = {}
    inner: _Inner
    inner_opt: _Inner | None = None
    many: list[_Inner] = Field(default_factory=list, max_length=3)
    anything: Any = None


def _wide_spec() -> CollectionSpec:
    return dataclasses.replace(
        probe_spec("tst_wide"), model=Wide, status_field=None, transitions={}, patchable=frozenset()
    )


@pytest.mark.parametrize(
    "bad",
    [
        dict(model=AllowExtra),
        dict(model=NotStrict),
        dict(indexes=(IndexSpec("ix", (("org_id", 1), ("name", 1))),)),  # tanpa unik bisnis
        dict(indexes=(IndexSpec("uq", (("name", 1),), unique=True, business_key=True),)),  # bukan org_id dulu
        dict(
            indexes=(
                IndexSpec("uq", (("org_id", 1), ("name", 1)), unique=True, business_key=True),
                IndexSpec("ttl", (("org_id", 1), ("created_at", 1)), ttl_seconds=60),  # TTL dua key
            )
        ),
        dict(status_field="note"),
        dict(status_field="nope"),
        dict(status_field=None),  # transitions tanpa status_field
        dict(patchable=frozenset({"status"})),
        dict(patchable=frozenset({"nope"})),
        dict(legacy_refs={"invoice": "name"}),
        dict(legacy_refs={"unit": "unit_id"}),  # bukan field model
        dict(model=DefinesVersion),
        dict(model=DefinesHistory),
        dict(model=HasDateField),  # bson_schema gagal dibangun
        dict(model=HasArbitrary),  # pydantic tidak bisa membuat JSON Schema
        dict(transitions={"draft": frozenset({"gone"})}),
        dict(transitions={"gone": frozenset({"open"})}),
        dict(name="Bad-Name"),
        dict(name="ab"),
    ],
)
def test_register_rejects_bad_specs(bad):
    spec = dataclasses.replace(probe_spec("tst_bad"), **bad)
    with pytest.raises(ValueError):
        schema.register(spec)
    with pytest.raises(errors.UnknownCollection):
        schema.get(spec.name)


def test_register_get_unregister_and_duplicate():
    spec = probe_spec("tst_reg")
    with temp_spec(spec):
        assert schema.get("tst_reg") is spec
        assert spec in schema.all_specs()
        with pytest.raises(ValueError):
            schema.register(probe_spec("tst_reg"))
    with pytest.raises(errors.UnknownCollection):
        schema.get("tst_reg")


def test_global_scope_and_single_key_ttl_allowed():
    spec = dataclasses.replace(
        probe_spec("tst_glob"),
        indexes=(
            IndexSpec(
                "uq_devices_refresh", (("name", 1),), unique=True, business_key=True, global_scope=True
            ),
            IndexSpec("ttl_g", (("created_at", 1),), ttl_seconds=0),
        ),
    )
    with temp_spec(spec):
        assert schema.get("tst_glob") is spec


def test_all_specs_sorted_by_name():
    with temp_spec(probe_spec("tst_zz")), temp_spec(probe_spec("tst_aa")):
        names = [s.name for s in schema.all_specs()]
        assert names == sorted(names) and {"tst_aa", "tst_zz"} <= set(names)


def test_bson_schema_mapping():
    s = schema.bson_schema(probe_spec("tst_map", estate_scoped=True))
    p = s["properties"]
    assert (
        s["bsonType"] == "object"
        and s["additionalProperties"] is False
        and p["_id"] == {"bsonType": "objectId"}
    )
    assert p["amount"]["bsonType"] == ["int", "long"] and p["note"]["bsonType"] == ["string", "null"]
    assert p["status"]["enum"] == ["draft", "open", "closed"] and p["created_at"]["bsonType"] == "date"
    assert p["history"]["maxItems"] == 20 and "estate_id" in s["required"] and "note" not in s["required"]
    assert s["required"] == sorted(s["required"])


def test_bson_schema_base_fields():
    s = schema.bson_schema(probe_spec("tst_base"))
    p = s["properties"]
    assert p["id"] == {"bsonType": "string", "minLength": 1} and p["org_id"] == p["id"]
    assert p["version"] == {"bsonType": ["int", "long"], "minimum": 1}
    assert p["updated_at"] == {"bsonType": "date"}
    actor = p["created_by"]
    assert actor["bsonType"] == "object" and actor["additionalProperties"] is False
    assert actor["required"] == ["id", "type"]
    assert actor["properties"]["type"]["enum"] == ["staff", "resident", "system", "device"]
    hist = p["history"]
    assert hist["bsonType"] == "array" and hist["items"]["properties"]["at"] == {"bsonType": "date"}
    assert hist["items"]["required"] == ["actor", "at", "from_state", "to_state"]
    assert hist["items"]["properties"]["reason"]["bsonType"] == ["string", "null"]
    assert "estate_id" not in p and "_id" not in s["required"]
    assert set(s["required"]) == {
        "id",
        "org_id",
        "version",
        "created_at",
        "created_by",
        "updated_at",
        "history",
        "name",
        "status",
        "amount",
    }
    for k in ("title", "description", "default", "examples", "$defs", "$ref"):
        assert k not in str(s.keys()) and f"'{k}'" not in str(s)


def test_bson_schema_conversions():
    s = schema.bson_schema(_wide_spec())
    p = s["properties"]
    assert p["name"] == {"bsonType": "string", "minLength": 2, "maxLength": 5, "pattern": "^[a-z]+$"}
    assert p["pos"] == {"bsonType": ["int", "long"], "minimum": 0, "exclusiveMinimum": True, "maximum": 9}
    assert p["ratio"] == {"bsonType": "double"} and p["flag"] == {"bsonType": "bool"}
    assert p["one"] == {"bsonType": "string", "enum": ["only"]}
    assert p["kind"] == {"bsonType": ["string", "null"], "enum": ["a", "b", None]}
    assert p["blob"] == {"bsonType": "object"}
    assert p["counts"] == {"bsonType": "object", "additionalProperties": {"bsonType": ["int", "long"]}}
    assert p["inner"]["required"] == ["k"] and p["inner"]["properties"]["when"]["bsonType"] == [
        "date",
        "null",
    ]
    assert (
        p["inner_opt"]["bsonType"] == ["object", "null"] and p["inner_opt"]["additionalProperties"] is False
    )
    assert p["many"]["bsonType"] == "array" and p["many"]["maxItems"] == 3
    assert p["many"]["items"]["properties"]["k"]["enum"] == ["x", "y"]
    assert p["anything"] == {}
    assert "history" not in p and "anything" not in s["required"] and "kind" not in s["required"]
    assert {"name", "pos", "ratio", "flag", "one", "blob", "counts", "inner", "many"} <= set(s["required"])
    assert schema.validator(_wide_spec()) == {"$jsonSchema": s}


@pytest.mark.parametrize("model", [HasDateField, HasTimeField, HasDuration, HasUnion, HasLooseNested])
def test_bson_schema_rejects_unsupported(model):
    with pytest.raises(ValueError):
        schema.bson_schema(probe_spec("tst_u", model=model))


def test_history_only_with_base_fields_and_status():
    assert "history" in schema.bson_schema(probe_spec("tst_h"))["required"]
    out = schema.bson_schema(specs.OUTBOX_EVENTS)  # base_fields=False walau punya status_field
    assert "history" not in out["properties"] and "history" not in out.get("required", [])


def test_bson_schema_rejects_date_type():
    with pytest.raises(ValueError):
        schema.bson_schema(probe_spec("tst_d", model=HasDateField))


def test_validate_fields_strict():
    spec = probe_spec("tst_vf")
    assert schema.validate_fields(spec, {"name": "a"}) == {"name": "a"}
    for bad in (
        {"name": 1},
        {"nope": 1},
        {"status": "open"},
        {"version": 3},
        {"amount": True},
        {"amount": 1.0},
    ):
        with pytest.raises(ValueError):
            schema.validate_fields(spec, bad)


def test_validate_fields_dumps_nested_and_keeps_constraints():
    spec = _wide_spec()
    out = schema.validate_fields(spec, {"inner": {"k": "x"}, "pos": 9, "kind": None})
    assert out == {"inner": {"k": "x", "when": None}, "pos": 9, "kind": None}
    for bad in ({"pos": 0}, {"pos": 10}, {"name": "A"}, {"inner": {"k": "z"}}, {"inner": {"k": "x", "q": 1}}):
        with pytest.raises(ValueError):
            schema.validate_fields(spec, bad)


def test_snapshot_shape():
    with temp_spec(probe_spec("tst_snap")):
        snap = schema.snapshot()["tst_snap"]
    assert snap["$jsonSchema"] == schema.bson_schema(probe_spec("tst_snap"))
    assert snap["owner"] == "platform_data.testing.specs" and snap["status_field"] == "status"
    assert snap["transitions"] == {"closed": ["open"], "draft": ["closed", "open"], "open": ["closed"]}
    assert snap["indexes"] == [
        {
            "name": "uq_tst_snap",
            "keys": [["org_id", 1], ["name", 1]],
            "unique": True,
            "partial": None,
            "ttl_seconds": None,
            "business_key": True,
            "global_scope": False,
        }
    ]


def test_platform_specs_registered():
    names = {s.name for s in registry.load_all()}
    assert PD_NAMES <= names
    assert registry.SPEC_MODULES == ("platform_data.specs",)


OWNERS = {
    "pd_idempotency_keys": ("platform_data.idempotency", "status", {"in_progress": ["completed"]}),
    "pd_outbox_events": (
        "platform_data.outbox",
        "status",
        {"pending": ["dead", "done"], "dead": ["pending"]},
    ),
    "pd_event_consumptions": ("platform_data.outbox", None, {}),
    "pd_state_transitions": ("platform_data.transitions", None, {}),
    "pd_doc_counters": ("platform_data.numbering", None, {}),
    "pd_dq_findings": ("platform_data.invariants", "status", {"open": ["resolved"], "resolved": ["open"]}),
    "pd_migration_runs": ("platform_data.migrations", None, {}),
    "pd_rate_counters": ("platform_data.rate", None, {}),
    "pd_instance_flags": ("platform_data.flags", None, {}),
}


def test_platform_spec_shapes():
    for s in registry.load_all():
        if s.name not in PD_NAMES:
            continue
        owner, status, trans = OWNERS[s.name]
        assert (s.owner, s.status_field) == (owner, status), s.name
        assert {k: sorted(v) for k, v in s.transitions.items()} == trans, s.name
        assert s.base_fields is False and s.design_card == "backend/platform_data/design_card.md", s.name
        assert not s.estate_scoped and not s.money, s.name
    ix = {i.name: i for i in specs.OUTBOX_EVENTS.indexes}
    assert ix["uq_outbox_dedup"].global_scope and ix["uq_outbox_dedup"].keys == (("dedup_key", 1),)
    assert ix["ix_outbox_claim"].global_scope and not ix["ix_outbox_org"].global_scope
    assert {i.name: i.ttl_seconds for i in specs.IDEMPOTENCY_KEYS.indexes} == {
        "uq_idem": None,
        "ttl_idem": 86400,
    }
    assert {i.name: i.ttl_seconds for i in specs.RATE_COUNTERS.indexes} == {
        "uq_rate_bucket": None,
        "ttl_rate": 0,
    }


# --- validator di MongoDB sungguhan: dokumen yang akan ditulis modul platform diterima ---


def _actor() -> dict:
    return ActorRef(type="system", id="job").model_dump()


def _pd_documents(now: datetime) -> dict[str, list[dict]]:
    """Dokumen persis seperti yang ditulis modul pemiliknya (Task 8-11); minimal = tanpa field |None."""
    later = now + timedelta(seconds=60)
    return {
        "pd_idempotency_keys": [
            {
                "id": "i1",
                "org_id": "o",
                "actor_key": "staff:u",
                "route": "POST /x",
                "key": "k1",
                "body_hash": "h",
                "status": "in_progress",
                "lease_until": later,
                "created_at": now,
            },
            specs.IDEMPOTENCY_KEYS.model(
                id="i2",
                org_id="o",
                actor_key="staff:u",
                route="POST /x",
                key="k2",
                body_hash="h",
                status="completed",
                lease_until=later,
                response_status=201,
                response_body={"id": "a", "n": 1},
                created_at=now,
                completed_at=now,
            ).model_dump(),
        ],
        "pd_outbox_events": [
            specs.OUTBOX_EVENTS.model(
                id="e1",
                org_id="o",
                topic="t.x",
                aggregate={"type": "estate", "id": "a"},
                payload={"id": "a"},
                dedup_key="d1",
                status="pending",
                attempts=0,
                available_at=now,
                created_at=now,
                updated_at=now,
            ).model_dump(),
            specs.OUTBOX_EVENTS.model(
                id="e2",
                org_id="o",
                topic="t.x",
                aggregate={"type": "estate", "id": "a"},
                payload={},
                dedup_key="d2",
                status="dead",
                attempts=7,
                available_at=now,
                lease_until=later,
                last_error="x" * 2000,
                created_at=now,
                updated_at=now,
                done_at=None,
            ).model_dump(),
        ],
        "pd_event_consumptions": [
            specs.EVENT_CONSUMPTIONS.model(
                id="c1", org_id="o", event_id="e1", handler="h", consumed_at=now
            ).model_dump()
        ],
        "pd_state_transitions": [
            specs.STATE_TRANSITIONS.model(
                id="s1",
                org_id="o",
                collection="estates",
                entity_id="x",
                field="status",
                from_state="draft",
                to_state="open",
                version=2,
                actor=ActorRef(type="staff", id="u"),
                at=now,
            ).model_dump(),
        ],
        "pd_doc_counters": [
            specs.DOC_COUNTERS.model(
                id="n1", org_id="o", scope="est", doc_type="INV", year=2027, value=1, updated_at=now
            ).model_dump()
        ],
        "pd_dq_findings": [
            specs.DQ_FINDINGS.model(
                id="q1",
                org_id="o",
                check="c",
                severity="critical",
                entity_key="k",
                entity_type="estate",
                entity_id="x",
                detail="d",
                status="open",
                first_seen_at=now,
                last_seen_at=now,
            ).model_dump(),
        ],
        "pd_migration_runs": [
            specs.MIGRATION_RUNS.model(id="m1", org_id="o", name="m", outcome="ok", ran_at=now).model_dump(),
            {"id": "m2", "org_id": "o", "name": "m", "outcome": "failed", "detail": "boom", "ran_at": later},
        ],
        "pd_rate_counters": [
            # rate.hit: upsert $inc count + $setOnInsert {id, org_id, bucket, window_start, expires_at}
            {
                "id": "r1",
                "org_id": "o",
                "bucket": "sos:hh1",
                "window_start": now,
                "expires_at": later,
                "count": 1,
            },
        ],
        "pd_instance_flags": [
            specs.INSTANCE_FLAGS.model(
                id="o", org_id="o", estate={"enabled": False}, updated_at=now
            ).model_dump(),
            specs.INSTANCE_FLAGS.model(
                id="o2",
                org_id="o2",
                estate={
                    "enabled": True,
                    "enabled_by": _actor(),
                    "enabled_at": now,
                    "disabled_by": None,
                    "disabled_at": None,
                },
                updated_at=now,
            ).model_dump(),
        ],
    }


_BAD_FIELD = {
    "pd_idempotency_keys": ("status", "done"),
    "pd_outbox_events": ("attempts", -1),
    "pd_event_consumptions": ("consumed_at", "2027-01-01"),
    "pd_state_transitions": ("version", 1),
    "pd_doc_counters": ("value", 0),
    "pd_dq_findings": ("severity", "info"),
    "pd_migration_runs": ("outcome", "maybe"),
    "pd_rate_counters": ("count", 0),
    "pd_instance_flags": ("estate", {"enabled": "yes"}),
}


async def _validated_collection(spec: CollectionSpec):
    name = f"vt_{spec.name}_{secrets.token_hex(3)}"
    database = collections.database()
    await database.create_collection(name, validator=schema.validator(spec), validationAction="error")
    return database[name]


async def test_pd_validators_accept_module_documents():
    docs = _pd_documents(bizdate.now_utc())
    assert set(docs) == PD_NAMES
    for spec in registry.load_all():
        if spec.name not in PD_NAMES:
            continue
        coll = await _validated_collection(spec)
        try:
            for d in docs[spec.name]:
                await coll.insert_one(dict(d))
            base = dict(docs[spec.name][0])
            for bad in (
                {**base, "stray": 1},
                {**base, _BAD_FIELD[spec.name][0]: _BAD_FIELD[spec.name][1]},
                {k: v for k, v in base.items() if k != "org_id"},
            ):
                with pytest.raises(WriteError) as ei:
                    await coll.insert_one(bad)
                assert ei.value.code == 121, spec.name
        finally:
            await coll.drop()


async def test_probe_validator_accepts_repo_document():
    spec = probe_spec("tst_vdoc", estate_scoped=True)
    now = bizdate.now_utc()
    doc = {
        **ProbeModel(name="a").model_dump(),
        "id": "p1",
        "org_id": "o",
        "estate_id": "e",
        "version": 1,
        "created_at": now,
        "updated_at": now,
        "created_by": _actor(),
        "history": [],
    }
    coll = await _validated_collection(spec)
    try:
        await coll.insert_one(dict(doc))
        entry = schema.HistoryEntry(
            from_state="draft", to_state="open", at=now, actor=ActorRef(type="staff", id="u")
        )
        await coll.insert_one(
            {**doc, "id": "p2", "history": [entry.model_dump()], "note": "n", "amount": 2**40}
        )
        for bad in (
            {**doc, "history": [{}] * 21},
            {k: v for k, v in doc.items() if k != "estate_id"},
            {**doc, "created_by": {"type": "robot", "id": "x"}},
            {**doc, "amount": 1.5},
        ):
            with pytest.raises(WriteError):
                await coll.insert_one(bad)
    finally:
        await coll.drop()


def test_status_spec_requires_initial_states():
    spec = dataclasses.replace(probe_spec("tst_noinit"), initial_states=frozenset())
    with pytest.raises(ValueError, match="initial_states"):
        schema.register(spec)


def test_initial_states_must_be_literal_values():
    spec = dataclasses.replace(probe_spec("tst_badinit"), initial_states=frozenset({"zzz"}))
    with pytest.raises(ValueError, match="initial_states"):
        schema.register(spec)


def test_global_scope_only_for_allowlisted_index():
    ix = IndexSpec("ix_x", (("phone", 1),), unique=True, business_key=True, global_scope=True)
    spec = dataclasses.replace(probe_spec("tst_glob"), indexes=(ix,))
    with pytest.raises(ValueError, match="global_scope"):
        schema.register(spec)
