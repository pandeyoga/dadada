"""G17: snapshot OpenAPI estate; berubah -> gagal (UPDATE_SNAPSHOTS=1)."""

import json
import os
from pathlib import Path

from estate import public_api
from platform_data.testing import openapi_diff

REPO = Path(__file__).resolve().parents[2]


def test_openapi_snapshot_matches(app):
    new = openapi_diff.estate_subset(app.openapi(), public_api.ROUTE_PREFIXES)
    path = REPO / "quality/openapi-estate.json"
    old = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {"paths": {}}
    if os.environ.get("UPDATE_SNAPSHOTS") == "1":
        br = openapi_diff.breaking_changes(old, new)
        assert not br or os.environ.get("OPENAPI_ALLOW_BREAKING"), (
            f"Perubahan memutus kompatibilitas: {br} — naikkan versi path"
        )
        path.write_text(
            json.dumps(new, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8"
        )
    assert json.loads(path.read_text(encoding="utf-8")) == json.loads(json.dumps(new)), (
        "OpenAPI estate berubah: jalankan ulang dengan UPDATE_SNAPSHOTS=1"
    )
