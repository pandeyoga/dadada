"""G17 di CI: bandingkan snapshot OpenAPI estate di basis (merge-base) dengan pohon kerja.

Perubahan yang memutus kompatibilitas hanya lolos bila setiap perubahan punya baris di
`quality/openapi-breaking-log.md` yang ditambahkan di perubahan ini (bukan baris lama). Entri lama
(baris `- `) tidak boleh diubah atau dihapus; entri baru hanya di akhir.

  python3 scripts/gates/g17_openapi_breaking.py --base <sha> [--fallback <ref>] [--write-log <alasan>]

`--base` yang kosong, nol semua (push cabang baru), atau tidak ada di riwayat diganti `--fallback`.
Bila `--base` diberikan tetapi hilang (force-push) dan fallback sama dengan HEAD, gate gagal: tidak ada
yang bisa dibandingkan. `--write-log` menambahkan baris untuk perubahan yang belum tercatat.
Exit 0 aman atau tercatat; 1 ada perubahan memutus tanpa catatan, log lama diubah, atau basis tidak
ditemukan (gagal-tertutup).
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SNAPSHOT = "quality/openapi-estate.json"

if str(REPO / "backend") not in sys.path:
    sys.path.insert(0, str(REPO / "backend"))

from platform_data.testing import openapi_diff  # noqa: E402


def _git(repo: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True, check=False)


def _is_sha(value: str | None) -> bool:
    return bool(value) and set(value) != {"0"}


def _exists(repo: Path, rev: str) -> bool:
    return _git(repo, "cat-file", "-e", f"{rev}^{{commit}}").returncode == 0


def resolve_base(repo: Path, base: str | None, fallback: str | None) -> str | None:
    """Merge-base kandidat pertama yang ada di riwayat dengan HEAD."""
    for cand in (base, fallback):
        if not _is_sha(cand) or not _exists(repo, cand):
            continue
        mb = _git(repo, "merge-base", cand, "HEAD")
        if mb.returncode == 0 and mb.stdout.strip():
            return mb.stdout.strip()
    return None


def snapshot_at(repo: Path, rev: str) -> dict:
    r = _git(repo, "show", f"{rev}:{SNAPSHOT}")
    return json.loads(r.stdout) if r.returncode == 0 else {"paths": {}}


def snapshot_now(repo: Path) -> dict:
    p = repo / SNAPSHOT
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {"paths": {}}


def _entries(text: str) -> list[str]:
    return [ln.rstrip() for ln in text.splitlines() if ln.startswith("- ")]


def added_log_lines(repo: Path, rev: str) -> list[str] | None:
    """Entri log di pohon kerja sesudah entri milik `rev`; None bila entri lama diubah atau dihapus.

    Berbasis isi, bukan `git diff`, supaya log yang belum di-commit juga terhitung saat dijalankan lokal.
    Kepala berkas (baris selain `- `) boleh diubah."""
    r = _git(repo, "show", f"{rev}:{openapi_diff.BREAKING_LOG}")
    old = _entries(r.stdout) if r.returncode == 0 else []
    p = repo / openapi_diff.BREAKING_LOG
    now = _entries(p.read_text(encoding="utf-8")) if p.exists() else []
    return now[len(old):] if now[: len(old)] == old else None


def evaluate(repo: Path, base: str | None, fallback: str | None) -> tuple[int, list[str], list[str]]:
    """(kode, pesan, perubahan memutus yang belum tercatat)."""
    mb = resolve_base(repo, base, fallback)
    if mb is None:
        msg = f"G17: basis tidak ditemukan (base={base!r}, fallback={fallback!r}); tidak bisa membandingkan"
        return 1, [msg], []
    head = _git(repo, "rev-parse", "HEAD").stdout.strip()
    if _is_sha(base) and not _exists(repo, base) and mb == head:
        return 1, [f"G17: basis {base[:12]} tidak ada di riwayat (force-push?) dan fallback sama dengan "
                   "HEAD; tidak ada pembanding. Periksa manual terhadap commit sebelum force-push."], []
    added = added_log_lines(repo, mb)
    if added is None:
        return 1, [f"G17: entri lama di {openapi_diff.BREAKING_LOG} diubah atau dihapus sejak {mb[:12]}. "
                   "Log hanya boleh ditambah di akhir; kembalikan baris lama."], []
    changes = openapi_diff.breaking_changes(snapshot_at(repo, mb), snapshot_now(repo))
    if not changes:
        return 0, [f"G17: tidak ada perubahan OpenAPI estate yang memutus sejak {mb[:12]}"], []
    missing = openapi_diff.unlogged(changes, added)
    if not missing:
        return 0, [f"G17: {len(changes)} perubahan memutus sejak {mb[:12]}, semuanya tercatat di log"], []
    msgs = [f"G17: perubahan memutus tanpa catatan di {openapi_diff.BREAKING_LOG} (basis {mb[:12]}):"]
    msgs += [f"  - {c}" for c in missing]
    msgs.append(
        "Naikkan versi path. Bila memang disengaja, catat dengan: python3 "
        "scripts/gates/g17_openapi_breaking.py --base <basis> --write-log '<alasan>', lalu commit log-nya "
        "(butuh penjaga data)."
    )
    return 1, msgs, missing


def check(repo: Path, base: str | None, fallback: str | None) -> tuple[int, list[str]]:
    code, msgs, _ = evaluate(repo, base, fallback)
    return code, msgs


def write_log(
    repo: Path, base: str | None, fallback: str | None, reason: str, day: str
) -> tuple[int, list[str]]:
    """Tambahkan baris log untuk perubahan memutus yang belum tercatat, lalu periksa ulang."""
    code, msgs, missing = evaluate(repo, base, fallback)
    if not missing:
        return code, msgs
    openapi_diff.append_log(repo / openapi_diff.BREAKING_LOG, day, reason, missing)
    code, msgs, _ = evaluate(repo, base, fallback)
    return code, [f"G17: {len(missing)} baris ditambahkan ke {openapi_diff.BREAKING_LOG}", *msgs]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--base", default=None)
    ap.add_argument("--fallback", default=None)
    ap.add_argument("--repo", default=str(REPO))
    ap.add_argument("--write-log", metavar="ALASAN", default=None,
                    help="catat perubahan memutus yang belum tercatat dengan alasan ini")
    args = ap.parse_args(argv)
    repo = Path(args.repo)
    if args.write_log is None:
        code, msgs = check(repo, args.base, args.fallback)
    elif (reason := openapi_diff.allow_reason(args.write_log)) is None:
        code, msgs = 1, ["G17: --write-log butuh alasan (bukan kosong/0/false/no)"]
    else:
        day = datetime.now(UTC).date().isoformat()
        code, msgs = write_log(repo, args.base, args.fallback, reason, day)
    print("\n".join(msgs))
    return code


if __name__ == "__main__":
    sys.exit(main())
