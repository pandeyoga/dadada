"""Catatan migrasi, probe transaksi, dan CLI cek T0."""

import json
import os
import subprocess
import sys
from pathlib import Path

from platform_data import collections, migrations, specs

BACKEND = str(Path(__file__).resolve().parent.parent)


async def test_record_run(schema):
    await migrations.record_run("org-mig", "m1", "ok", "x" * 3000)
    doc = await collections.raw(specs.MIGRATION_RUNS).find_one({"org_id": "org-mig", "name": "m1"})
    doc.pop("_id")
    specs.MIGRATION_RUNS.model.model_validate(doc, strict=True)


async def test_tx_probe_and_cli(schema):
    assert await migrations.tx_probe() is True
    assert await collections.raw(specs.MIGRATION_RUNS).count_documents({"name": "t0_tx_probe"}) == 0
    p = subprocess.run(
        [sys.executable, "-m", "platform_data.t0_check"],
        cwd=BACKEND,
        capture_output=True,
        text=True,
        env={**os.environ},
        check=False,
    )
    assert p.returncode == 0, p.stderr
    assert json.loads(p.stdout) == {"replica_set": True, "tx_probe": True}
    org = os.environ.get("DEFAULT_ORG_ID") or "org-sipro"
    rec = await collections.raw(specs.MIGRATION_RUNS).find_one({"org_id": org, "name": "t0_check"})
    assert rec["outcome"] == "ok"
