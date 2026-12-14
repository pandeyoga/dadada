"""CollectionSpec -> `$jsonSchema`; daftar spec terdaftar; validasi field ketat per field.

Model pydantic adalah sumber kebenaran skema dokumen. `bson_schema` menerjemahkan
`model_json_schema()` ke dialek `$jsonSchema` MongoDB (draft 4 + bsonType), lalu menambahkan
field dasar yang ditulis repo (id, org_id, version, ..., estate_id, history).
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import asdict, dataclass, field
from datetime import datetime
from typing import Annotated, Any, Literal, NoReturn, get_args, get_origin

from pydantic import BaseModel, ConfigDict, Field, PydanticUserError, TypeAdapter, ValidationError

from platform_data import errors


class ActorRef(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)
    type: Literal["staff", "resident", "system", "device"]
    id: str = Field(min_length=1)


class HistoryEntry(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    from_state: str
    to_state: str
    at: datetime
    actor: ActorRef
    reason: str | None = None


@dataclass(frozen=True)
class IndexSpec:
    name: str
    keys: tuple[tuple[str, int], ...]
    unique: bool = False
    partial: Mapping[str, Any] | None = None
    ttl_seconds: int | None = None
    business_key: bool = False
    global_scope: bool = False


@dataclass(frozen=True)
class CollectionSpec:
    name: str
    model: type[BaseModel]
    owner: str
    indexes: tuple[IndexSpec, ...]
    design_card: str
    status_field: str | None = None
    transitions: Mapping[str, frozenset[str]] = field(default_factory=dict)
    initial_states: frozenset[str] = frozenset()
    patchable: frozenset[str] = frozenset()
    estate_scoped: bool = False
    base_fields: bool = True
    money: bool = False
    retention: str = "permanent"
    legacy_refs: Mapping[str, str] = field(default_factory=dict)


BASE_FIELDS = ("id", "org_id", "version", "created_at", "created_by", "updated_at")
LEGACY_REF_KINDS = frozenset({"unit", "customer", "project", "handover"})
HISTORY_MAX = 20
# Satu-satunya indeks yang boleh `global_scope=True` (tanpa awalan org_id).
GLOBAL_SCOPE_INDEXES = frozenset({"uq_outbox_dedup", "ix_outbox_claim", "uq_devices_refresh"})

_NAME_RE = re.compile(r"^[a-z][a-z0-9_]{2,62}$")
_REGISTRY: dict[str, CollectionSpec] = {}


# --- registry ---------------------------------------------------------------------------------


def register(spec: CollectionSpec) -> CollectionSpec:
    """Daftarkan spec setelah lolos semua aturan; pelanggaran -> ValueError."""
    _check(spec)
    _REGISTRY[spec.name] = spec
    return spec


def unregister(name: str) -> None:
    """Hanya untuk tes (dipakai `platform_data.testing.specs.temp_spec`)."""
    _REGISTRY.pop(name, None)


def get(name: str) -> CollectionSpec:
    try:
        return _REGISTRY[name]
    except KeyError:
        raise errors.UnknownCollection(context={"collection": name}) from None


def all_specs() -> tuple[CollectionSpec, ...]:
    return tuple(_REGISTRY[n] for n in sorted(_REGISTRY))


def _fail(spec: CollectionSpec, why: str) -> NoReturn:
    raise ValueError(f"spec `{getattr(spec, 'name', '?')}` ditolak: {why}")


def _literal_values(annotation: Any) -> tuple[Any, ...] | None:
    return get_args(annotation) if get_origin(annotation) is Literal else None


def _check(spec: CollectionSpec) -> None:
    # 1. nama
    if not isinstance(spec.name, str) or not _NAME_RE.fullmatch(spec.name):
        _fail(spec, "nama harus cocok ^[a-z][a-z0-9_]{2,62}$")
    if spec.name in _REGISTRY:
        _fail(spec, "nama sudah terdaftar")
    # 2. model ketat
    model = spec.model
    if not (isinstance(model, type) and issubclass(model, BaseModel)):
        _fail(spec, "model harus turunan pydantic BaseModel")
    cfg = model.model_config
    if cfg.get("extra") != "forbid" or cfg.get("strict") is not True:
        _fail(spec, 'model wajib ConfigDict(extra="forbid", strict=True)')
    fields = model.model_fields
    # 3. indeks unik bisnis
    if not any(ix.unique and ix.business_key for ix in spec.indexes):
        _fail(spec, "wajib ada indeks unique=True dan business_key=True")
    # 4. bentuk indeks
    for ix in spec.indexes:
        if not ix.keys:
            _fail(spec, f"indeks `{ix.name}` tanpa key")
        if ix.global_scope and ix.name not in GLOBAL_SCOPE_INDEXES:
            _fail(spec, f"global_scope hanya untuk indeks {sorted(GLOBAL_SCOPE_INDEXES)}")
        if ix.ttl_seconds is not None:
            if len(ix.keys) != 1:
                _fail(spec, f"indeks TTL `{ix.name}` harus tepat satu key")
        elif not ix.global_scope and ix.keys[0] != ("org_id", 1):
            _fail(spec, f"indeks `{ix.name}` harus diawali ('org_id', 1) (atau global_scope=True)")
    # 5. status_field + transitions
    if spec.status_field is not None:
        fi = fields.get(spec.status_field)
        values = _literal_values(fi.annotation) if fi is not None else None
        if not values or not all(isinstance(v, str) for v in values):
            _fail(spec, f"status_field `{spec.status_field}` harus field model bertipe Literal string")
        allowed = set(values)
        for src, dsts in spec.transitions.items():
            if src not in allowed or not set(dsts) <= allowed:
                _fail(spec, f"transisi {src!r} -> {sorted(dsts)} di luar nilai Literal {sorted(allowed)}")
        if not spec.initial_states or not set(spec.initial_states) <= allowed:
            _fail(spec, f"initial_states wajib tidak kosong dan subset nilai Literal {sorted(allowed)}")
    elif spec.transitions:
        _fail(spec, "transitions tanpa status_field")
    elif spec.initial_states:
        _fail(spec, "initial_states tanpa status_field")
    # 6. patchable
    bad = set(spec.patchable) - (set(fields) - {spec.status_field})
    if bad:
        _fail(spec, f"patchable bukan field model (atau = status_field): {sorted(bad)}")
    # 7. legacy_refs
    for kind, ref_field in spec.legacy_refs.items():
        if kind not in LEGACY_REF_KINDS:
            _fail(spec, f"legacy_refs kind {kind!r} tidak dikenal; pilih {sorted(LEGACY_REF_KINDS)}")
        if ref_field not in fields:
            _fail(spec, f"legacy_refs[{kind!r}] = {ref_field!r} bukan field model")
    # 8. field dasar milik repo
    if spec.base_fields:
        clash = set(fields) & {*BASE_FIELDS, "estate_id", "history"}
        if clash:
            _fail(spec, f"model tidak boleh mendefinisikan field dasar: {sorted(clash)}")
    # 9. skema bisa dibangun
    try:
        bson_schema(spec)
    except ValueError as e:
        _fail(spec, f"skema tidak bisa dibangun: {e}")


# --- pydantic JSON Schema -> $jsonSchema ------------------------------------------------------

_DROP = frozenset({"title", "description", "default", "examples"})
_STR_KEYS = ("minLength", "maxLength", "pattern")
_ARR_KEYS = ("minItems", "maxItems", "uniqueItems")
_NUM_KEYS = ("multipleOf",)
_NULL = {"type": "null"}
_UNSUPPORTED_FORMATS = {"date", "time", "duration"}


def _as_list(bt: Any) -> list[str]:
    return [bt] if isinstance(bt, str) else list(bt)


def _is_nullable(s: Mapping[str, Any]) -> bool:
    if not s:
        return True  # Any
    if "bsonType" in s:
        return "null" in _as_list(s["bsonType"])
    return None in s.get("enum", ())


def _nullable(s: dict[str, Any]) -> dict[str, Any]:
    if not s:
        return s
    out = dict(s)
    if "bsonType" in out:
        bts = _as_list(out["bsonType"])
        out["bsonType"] = bts if "null" in bts else [*bts, "null"]
    if "enum" in out and None not in out["enum"]:
        out["enum"] = [*out["enum"], None]
    if "bsonType" not in out and "enum" not in out:
        raise ValueError("tipe nullable tanpa bsonType/enum tidak didukung")
    return out


def _bounds(node: dict[str, Any], out: dict[str, Any]) -> None:
    """JSON Schema 2020-12 (exclusive* = angka) -> draft 4 MongoDB (exclusive* = bool + minimum)."""
    for inc, exc in (("minimum", "exclusiveMinimum"), ("maximum", "exclusiveMaximum")):
        if inc in node and exc in node:
            raise ValueError(f"{inc} dan {exc} bersamaan tidak didukung")
        if inc in node:
            out[inc] = node.pop(inc)
        elif exc in node:
            out[inc] = node.pop(exc)
            out[exc] = True
    for k in _NUM_KEYS:
        if k in node:
            out[k] = node.pop(k)


def _object(node: dict[str, Any], defs: Mapping[str, Any], stack: tuple[str, ...]) -> dict[str, Any]:
    props = node.pop("properties", None)
    node.pop("required", None)  # dihitung ulang: wajib = semua field yang tidak nullable
    addl = node.pop("additionalProperties", None)
    if props is not None:
        if addl not in (None, False):
            raise ValueError("model bersarang wajib extra='forbid' (bukan 'allow')")
        conv = {k: _conv(v, defs, stack) for k, v in props.items()}
        out: dict[str, Any] = {"bsonType": "object", "properties": conv, "additionalProperties": False}
        req = sorted(k for k, v in conv.items() if not _is_nullable(v))
        if req:
            out["required"] = req
        return out
    out = {"bsonType": "object"}
    if isinstance(addl, Mapping) and addl:
        out["additionalProperties"] = _conv(addl, defs, stack)
    elif addl not in (None, True) and addl != {}:
        raise ValueError(f"additionalProperties {addl!r} tidak didukung")
    return out


def _conv(node: Mapping[str, Any], defs: Mapping[str, Any], stack: tuple[str, ...]) -> dict[str, Any]:
    node = {k: v for k, v in node.items() if k not in _DROP}
    if "$ref" in node:
        ref = node.pop("$ref")
        name = ref.removeprefix("#/$defs/")
        if name == ref or name not in defs:
            raise ValueError(f"$ref tidak dikenal: {ref}")
        if name in stack:
            raise ValueError(f"model rekursif tidak didukung: {name}")
        return _conv({**defs[name], **node}, defs, (*stack, name))
    if "allOf" in node:
        parts = node.pop("allOf")
        if len(parts) != 1:
            raise ValueError("allOf lebih dari satu skema tidak didukung")
        return _conv({**parts[0], **node}, defs, stack)
    if "anyOf" in node:
        branches = node.pop("anyOf")
        others = [b for b in branches if b != _NULL]
        if node or len(others) != 1 or len(branches) != 2:
            raise ValueError("union selain `X | None` tidak didukung")
        return _nullable(_conv(others[0], defs, stack))
    if not node:
        return {}  # Any
    t = node.pop("type", None)
    fmt = node.pop("format", None)
    out: dict[str, Any] = {}
    if "const" in node:
        out["enum"] = [node.pop("const")]
    if "enum" in node:
        if "enum" in out:
            raise ValueError("const dan enum bersamaan tidak didukung")
        out["enum"] = list(node.pop("enum"))
    if fmt is not None and (t != "string" or fmt != "date-time"):
        if fmt in _UNSUPPORTED_FORMATS:
            raise ValueError(f"tipe format `{fmt}` tidak didukung; pakai string `*_date` dengan pattern")
        raise ValueError(f"format `{fmt}` tidak didukung")
    if t == "string" and fmt == "date-time":
        if out or node:
            raise ValueError("datetime dengan batasan tambahan tidak didukung")
        return {"bsonType": "date"}
    if t == "string":
        out["bsonType"] = "string"
        out.update({k: node.pop(k) for k in _STR_KEYS if k in node})
    elif t == "integer":
        out["bsonType"] = ["int", "long"]
        _bounds(node, out)
    elif t == "number":
        out["bsonType"] = "double"
        _bounds(node, out)
    elif t == "boolean":
        out["bsonType"] = "bool"
    elif t == "null":
        out["bsonType"] = "null"
    elif t == "array":
        out["bsonType"] = "array"
        if "items" in node:
            out["items"] = _conv(node.pop("items"), defs, stack)
        out.update({k: node.pop(k) for k in _ARR_KEYS if k in node})
    elif t == "object":
        out.update(_object(node, defs, stack))
    elif t is not None or "enum" not in out:
        raise ValueError(f"tipe JSON Schema tidak didukung: {t!r}")
    if node:
        raise ValueError(f"kata kunci JSON Schema tidak didukung: {sorted(node)}")
    return out


def _model_schema(model: type[BaseModel]) -> dict[str, Any]:
    try:
        js = model.model_json_schema(by_alias=False)
    except PydanticUserError as e:
        raise ValueError(f"model {model.__name__} tidak bisa dibuat JSON Schema: {e}") from e
    defs = js.pop("$defs", {})
    out = _conv(js, defs, (model.__name__,))
    if out.get("bsonType") != "object" or "properties" not in out:
        raise ValueError(f"model {model.__name__} bukan objek")
    return out


def bson_schema(spec: CollectionSpec) -> dict:
    root = _model_schema(spec.model)
    props: dict[str, Any] = {"_id": {"bsonType": "objectId"}, **root["properties"]}
    if spec.base_fields:
        ident = {"bsonType": "string", "minLength": 1}
        props.update(
            id=dict(ident),
            org_id=dict(ident),
            version={"bsonType": ["int", "long"], "minimum": 1},
            created_at={"bsonType": "date"},
            created_by=_model_schema(ActorRef),
            updated_at={"bsonType": "date"},
        )
    if spec.estate_scoped:
        props["estate_id"] = {"bsonType": "string", "minLength": 1}
    if spec.base_fields and spec.status_field:
        props["history"] = {
            "bsonType": "array",
            "maxItems": HISTORY_MAX,
            "items": _model_schema(HistoryEntry),
        }
    out: dict[str, Any] = {"bsonType": "object", "properties": props, "additionalProperties": False}
    req = sorted(k for k, v in props.items() if k != "_id" and not _is_nullable(v))
    if req:
        out["required"] = req
    return out


def validator(spec: CollectionSpec) -> dict:
    return {"$jsonSchema": bson_schema(spec)}


# --- validasi field (patch / set_fields) --------------------------------------------------------


def _adapter(spec: CollectionSpec, name: str) -> TypeAdapter:
    fi = spec.model.model_fields[name]
    ann = Annotated[(fi.annotation, *fi.metadata)] if fi.metadata else fi.annotation
    return TypeAdapter(ann)


def validate_fields(spec: CollectionSpec, fields: Mapping[str, Any]) -> dict:
    """Validasi ketat per field; kembalikan nilai siap-Mongo (model bersarang -> dict)."""
    out: dict[str, Any] = {}
    for k, v in fields.items():
        if k in BASE_FIELDS or k == spec.status_field or k not in spec.model.model_fields:
            raise ValueError(f"field `{k}` tidak boleh diubah lewat validate_fields")
        ta = _adapter(spec, k)
        try:
            out[k] = ta.dump_python(ta.validate_python(v, strict=True))
        except ValidationError as e:
            why = "; ".join(f"{err['type']}: {err['msg']}" for err in e.errors(include_input=False))
            raise ValueError(f"field `{k}` tidak valid: {why}") from None
    return out


# --- snapshot G16 -----------------------------------------------------------------------------


def snapshot() -> dict:
    out: dict[str, Any] = {}
    for s in all_specs():
        out[s.name] = {
            "$jsonSchema": bson_schema(s),
            "indexes": [{**asdict(ix), "keys": [list(k) for k in ix.keys]} for ix in s.indexes],
            "owner": s.owner,
            "status_field": s.status_field,
            "transitions": {k: sorted(v) for k, v in sorted(s.transitions.items())},
        }
    return out
