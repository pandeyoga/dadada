"""Spec uji: model probe, pabrik `probe_spec`, dan `temp_spec` (register ... unregister)."""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from typing import Literal

from pydantic import BaseModel, ConfigDict

from platform_data import schema
from platform_data.money import Rupiah
from platform_data.schema import CollectionSpec, IndexSpec


class ProbeModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    name: str
    status: Literal["draft", "open", "closed"] = "draft"
    amount: Rupiah = 0
    note: str | None = None


def probe_spec(
    name: str,
    *,
    estate_scoped: bool = False,
    money: bool = False,
    legacy_refs: Mapping[str, str] | None = None,
    model: type[BaseModel] = ProbeModel,
) -> CollectionSpec:
    return CollectionSpec(
        name=name,
        model=model,
        owner="platform_data.testing.specs",
        indexes=(IndexSpec(f"uq_{name}", (("org_id", 1), ("name", 1)), unique=True, business_key=True),),
        design_card="-",
        status_field="status",
        transitions={
            "draft": frozenset({"open", "closed"}),
            "open": frozenset({"closed"}),
            "closed": frozenset({"open"}),
        },
        patchable=frozenset({"name", "note", "amount"}),
        estate_scoped=estate_scoped,
        money=money,
        legacy_refs=dict(legacy_refs or {}),
    )


@contextmanager
def temp_spec(spec: CollectionSpec) -> Iterator[CollectionSpec]:
    schema.register(spec)
    try:
        yield spec
    finally:
        schema.unregister(spec.name)
