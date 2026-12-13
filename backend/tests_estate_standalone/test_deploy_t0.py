"""T0 per instance (opt-in MONGO_TOPOLOGY=replset): override compose + skrip.

Instance lama tak berubah (DD-25).
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[2]
DEPLOY = REPO / "deploy"


def test_rs_override_contents():
    rs = yaml.safe_load((DEPLOY / "compose.instance.rs.yml").read_text())
    cmd = rs["services"]["mongo"]["command"]
    assert cmd[cmd.index("--replSet") + 1] == "rs0" and "--bind_ip_all" in cmd
    assert cmd[cmd.index("--oplogSize") + 1] == "1024"
    assert "/dev/null" not in json.dumps(rs)
    assert rs["services"]["mongo"]["logging"]["driver"] == "json-file"
    hc = " ".join(rs["services"]["mongo"]["healthcheck"]["test"])
    assert "rs.initiate" in hc and "isWritablePrimary" in hc
    assert rs["services"]["backend"]["environment"]["MONGO_URL"].endswith("?replicaSet=rs0")


def test_old_instances_untouched():
    base = yaml.safe_load((DEPLOY / "compose.instance.yml").read_text())
    assert "--replSet" not in base["services"]["mongo"]["command"]
    assert "/api/health" in " ".join(base["services"]["backend"]["healthcheck"]["test"])
    assert "/api/estate/ready" not in (DEPLOY / "update.sh").read_text()


def test_scripts_wire_topology():
    lib = (DEPLOY / "lib.sh").read_text()
    add = (DEPLOY / "add_instance.sh").read_text()
    bk = (DEPLOY / "backup.sh").read_text()
    assert "COMPOSE_RS_FILE" in lib and "MONGO_TOPOLOGY" in lib and "replset" in lib
    assert "MONGO_TOPOLOGY=replset" in add
    assert "--oplog --archive --gzip" in bk and "--oplogReplay" in bk
    assert 'mongodump --db "$2" --archive --gzip' in bk


def test_bash_syntax():
    for f in ("lib.sh", "add_instance.sh", "backup.sh"):
        assert subprocess.run(["bash", "-n", str(DEPLOY / f)]).returncode == 0
