"""G16: snapshot skema semua spec terdaftar. Berubah -> gagal, kecuali UPDATE_SNAPSHOTS=1."""

import importlib
import json
import os
from pathlib import Path

from estate.spec_modules import SPEC_MODULES
from platform_data import registry, schema

REPO = Path(__file__).resolve().parents[2]


def test_schema_snapshot_matches():
    for mod in SPEC_MODULES:  # seam sama dengan scripts/gates/common.load_specs: tak bergantung urutan tes
        importlib.import_module(mod)
    registry.load_all()
    path = REPO / "quality/schema-snapshot.json"
    snap = schema.snapshot()
    if os.environ.get("UPDATE_SNAPSHOTS") == "1":
        path.write_text(
            json.dumps(snap, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8"
        )
    assert json.loads(path.read_text(encoding="utf-8")) == json.loads(json.dumps(snap)), (
        "Skema berubah: jalankan ulang dengan UPDATE_SNAPSHOTS=1 dan minta ulasan penjaga data"
    )
