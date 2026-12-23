"""Perilaku `deploy/backup.sh` dengan `docker` tiruan di PATH (skrip asli, tanpa container sungguhan)."""

from __future__ import annotations

import gzip
import os
import shutil
import subprocess
import time
from pathlib import Path

import pytest

DEPLOY = Path(__file__).resolve().parents[2] / "deploy"

FAKE_DOCKER = r"""#!/usr/bin/env bash
echo "$*" >> "$FAKE_LOG"
if [ "$1" = compose ]; then
  proj=lama; [ "$2" = -p ] && proj="$3"
  case "$*" in
    *"ps -q mongo"*) case " $FAKE_DOWN " in *" $proj "*) ;; *) echo "cid-$proj" ;; esac ;;
  esac
  exit 0
fi
shift; [ "$1" = -i ] && shift
cid="$1"; shift
case "$1" in
  mongodump)
    case " $FAKE_FAIL " in *" $cid "*) printf 'terpotong'; exit 1 ;; esac
    case " $FAKE_TRUNCATED " in *" $cid "*) echo "$*" | gzip | head -c 12; exit 0 ;; esac
    echo "$*" | gzip ;;
  mongorestore) cat > /dev/null ;;
esac
"""


class Vps:
    """Salinan `deploy/` di folder sementara dengan beberapa instance."""

    def __init__(self, root: Path):
        self.deploy = root / "deploy"
        (self.deploy / "instances").mkdir(parents=True)
        for f in ("backup.sh", "lib.sh"):
            shutil.copy(DEPLOY / f, self.deploy / f)
        self.log = root / "docker.log"
        self.log.touch()
        fake = root / "bin" / "docker"
        fake.parent.mkdir()
        fake.write_text(FAKE_DOCKER)
        fake.chmod(0o755)
        self.path = f"{fake.parent}:{os.environ['PATH']}"

    def add(self, name: str, *extra: str, newline: str = "\n") -> None:
        lines = [f"COMPOSE_PROJECT_NAME={name}", *(extra or ("DB_NAME=sipro",)), ""]
        (self.deploy / "instances" / f"{name}.env").write_bytes(newline.join(lines).encode())

    def run(self, *args: str, **fake: str) -> subprocess.CompletedProcess:
        env = {"PATH": self.path, "HOME": str(self.deploy), "FAKE_LOG": str(self.log)}
        env |= {f"FAKE_{k.upper()}": v for k, v in fake.items()}
        cmd = ["bash", str(self.deploy / "backup.sh"), *args]
        pipe, out = subprocess.PIPE, subprocess.STDOUT
        return subprocess.run(cmd, env=env, stdout=pipe, stderr=out, text=True, timeout=30)

    def files(self, name: str) -> list[Path]:
        return sorted((self.deploy / "backups" / name).glob("*"))

    def calls(self, word: str) -> list[str]:
        return [ln for ln in self.log.read_text().splitlines() if word in ln]


@pytest.fixture
def vps(tmp_path):
    return Vps(tmp_path)


def _old_archive(vps: Vps, name: str) -> Path:
    p = vps.deploy / "backups" / name / f"sipro-{name}-2026-01-01_0200.archive.gz"
    p.parent.mkdir(parents=True)
    p.write_bytes(gzip.compress(b"lama"))
    old = time.time() - 40 * 86400
    os.utime(p, (old, old))
    return p


def test_failed_instance_does_not_stop_the_next(vps):
    for n in ("a", "b", "c"):
        vps.add(n)
    r = vps.run(fail="cid-b")
    assert [len(vps.files(n)) for n in ("a", "b", "c")] == [1, 0, 1], r.stdout
    assert r.returncode != 0 and "GAGAL: backup gagal: b" in r.stdout


def test_truncated_archive_is_removed_and_reported(vps):
    vps.add("a")
    r = vps.run(truncated="cid-a")
    assert vps.files("a") == [] and r.returncode != 0 and "backup gagal: a" in r.stdout


def test_old_archives_are_deleted_only_after_a_good_backup(vps):
    vps.add("a")
    vps.add("b")
    old_a, old_b = _old_archive(vps, "a"), _old_archive(vps, "b")
    vps.run(fail="cid-b")
    assert not old_a.exists() and old_b.exists()


def test_all_good_exits_zero(vps):
    vps.add("a")
    vps.add("b")
    r = vps.run()
    assert r.returncode == 0, r.stdout
    files = vps.files("a") + vps.files("b")
    assert len(files) == 2 and all(f.name.endswith(".archive.gz") for f in files)
    assert all(gzip.decompress(f.read_bytes()) for f in files)


def test_stopped_mongo_is_skipped_in_full_run_but_fails_when_asked_by_name(vps):
    vps.add("a")
    vps.add("mati")
    full = vps.run(down="mati")
    assert full.returncode == 0 and "mongo 'mati' tidak jalan" in full.stdout and len(vps.files("a")) == 1
    named = vps.run("mati", down="mati")
    assert named.returncode != 0 and "backup gagal: mati" in named.stdout


def test_full_run_that_backed_up_nothing_fails(vps):
    vps.add("a")
    r = vps.run(down="a")
    assert r.returncode != 0 and "tidak ada instance yang ter-backup" in r.stdout


@pytest.mark.parametrize("raw", ["replset", '"replset"', "'replset'", "replset "])
@pytest.mark.parametrize("newline", ["\n", "\r\n"])
def test_topology_is_read_despite_quotes_and_crlf(vps, raw, newline):
    vps.add("a", "DB_NAME=sipro", f"MONGO_TOPOLOGY={raw}", newline=newline)
    r = vps.run()
    assert r.returncode == 0, r.stdout
    assert vps.calls("mongodump") == ["exec cid-a mongodump --oplog --archive --gzip"]
    assert "compose.instance.rs.yml" in vps.calls("ps -q mongo")[0]


def test_unknown_topology_fails_that_instance_only(vps):
    vps.add("a", "DB_NAME=sipro", "MONGO_TOPOLOGY=replicaset")
    vps.add("b")
    r = vps.run()
    assert r.returncode != 0 and "MONGO_TOPOLOGY" in r.stdout and "backup gagal: a" in r.stdout
    assert vps.files("a") == [] and len(vps.files("b")) == 1


def test_quoted_db_name_is_not_passed_with_its_quotes(vps):
    """`--db '"sipro"'` membackup DB yang tidak ada: arsip kosong yang tampak berhasil."""
    vps.add("a", 'DB_NAME="sipro"')
    vps.run()
    assert vps.calls("mongodump") == ["exec cid-a mongodump --db sipro --archive --gzip"]


def test_missing_db_name_fails(vps):
    vps.add("a", "DB_NAME=")
    r = vps.run()
    assert r.returncode != 0 and vps.calls("mongodump") == [] and "DB_NAME" in r.stdout


def test_restore_refuses_corrupt_archive_before_touching_data(vps, tmp_path):
    vps.add("a")
    bad = tmp_path / "rusak.archive.gz"
    bad.write_bytes(gzip.compress(b"x" * 500)[:-9])
    r = vps.run("restore", "a", str(bad))
    assert r.returncode != 0 and "rusak" in r.stdout and vps.calls("mongorestore") == []


@pytest.mark.parametrize(
    ("topology", "says", "args"),
    [
        ("", "DB 'sipro'", "--drop --nsInclude=sipro.*"),
        ("replset", "SEMUA database", "--drop --oplogReplay"),
    ],
)
def test_restore_says_what_it_overwrites(vps, tmp_path, topology, says, args):
    vps.add("a", "DB_NAME=sipro", f"MONGO_TOPOLOGY={topology}")
    good = tmp_path / "baik.archive.gz"
    good.write_bytes(gzip.compress(b"isi"))
    r = vps.run("restore", "a", str(good))
    assert r.returncode == 0, r.stdout
    assert says in r.stdout and vps.calls("mongorestore")[0].endswith(args)
    assert vps.calls("restart backend")


def test_single_stack_mode_also_leaves_no_broken_archive(vps):
    (vps.deploy / ".env").write_text("DB_NAME=sipro\n")
    bad = vps.run(fail="cid-lama")
    assert bad.returncode != 0 and vps.files("") == []
    good = vps.run()
    assert good.returncode == 0 and len(vps.files("")) == 1, good.stdout
