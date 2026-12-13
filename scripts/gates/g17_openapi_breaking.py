"""G17 di CI: bandingkan snapshot OpenAPI estate di basis (merge-base) dengan pohon kerja.

Perubahan yang memutus kompatibilitas hanya lolos bila setiap perubahan punya baris di
`quality/openapi-breaking-log.md` yang ditambahkan di perubahan ini (bukan baris lama).

  python3 scripts/gates/g17_openapi_breaking.py --base <sha> [--fallback <ref>]

`--base` yang kosong, nol semua (push cabang baru), atau tidak ada di riwayat diganti `--fallback`.
Exit 0 aman atau tercatat; 1 ada perubahan memutus tanpa catatan, atau basis tidak ditemukan
(gagal-tertutup).
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from collections import Counter
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SNAPSHOT = "quality/openapi-estate.json"

if str(REPO / "backend") not in sys.path:
    sys.path.insert(0, str(REPO / "backend"))

from platform_data.testing import openapi_diff  # noqa: E402


def _git(repo: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True, check=False)


def resolve_base(repo: Path, base: str | None, fallback: str | None) -> str | None:
    """Merge-base kandidat pertama yang ada di riwayat dengan HEAD."""
    for cand in (base, fallback):
        if not cand or set(cand) == {"0"}:
            continue
        if _git(repo, "cat-file", "-e", f"{cand}^{{commit}}").returncode != 0:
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


def added_log_lines(repo: Path, rev: str) -> list[str]:
    """Baris log di pohon kerja yang tidak ada di `rev` (selisih multiset; log hanya ditambah).

    Berbasis isi, bukan `git diff`, supaya log yang belum di-commit juga terhitung saat dijalankan lokal."""
    r = _git(repo, "show", f"{rev}:{openapi_diff.BREAKING_LOG}")
    remaining = Counter(r.stdout.splitlines() if r.returncode == 0 else [])
    p = repo / openapi_diff.BREAKING_LOG
    out: list[str] = []
    for ln in p.read_text(encoding="utf-8").splitlines() if p.exists() else []:
        if remaining[ln] > 0:
            remaining[ln] -= 1
        else:
            out.append(ln)
    return out


def check(repo: Path, base: str | None, fallback: str | None) -> tuple[int, list[str]]:
    mb = resolve_base(repo, base, fallback)
    if mb is None:
        msg = f"G17: basis tidak ditemukan (base={base!r}, fallback={fallback!r}); tidak bisa membandingkan"
        return 1, [msg]
    changes = openapi_diff.breaking_changes(snapshot_at(repo, mb), snapshot_now(repo))
    if not changes:
        return 0, [f"G17: tidak ada perubahan OpenAPI estate yang memutus sejak {mb[:12]}"]
    missing = openapi_diff.unlogged(changes, added_log_lines(repo, mb))
    if not missing:
        return 0, [f"G17: {len(changes)} perubahan memutus sejak {mb[:12]}, semuanya tercatat di log"]
    msgs = [f"G17: perubahan memutus tanpa catatan di {openapi_diff.BREAKING_LOG} (basis {mb[:12]}):"]
    msgs += [f"  - {c}" for c in missing]
    msgs.append(
        "Naikkan versi path. Bila memang disengaja: UPDATE_SNAPSHOTS=1 OPENAPI_ALLOW_BREAKING=<alasan> "
        "pada tests_estate/test_g17_openapi_snapshot.py, lalu commit log-nya (butuh penjaga data)."
    )
    return 1, msgs


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--base", default=None)
    ap.add_argument("--fallback", default=None)
    ap.add_argument("--repo", default=str(REPO))
    args = ap.parse_args(argv)
    code, msgs = check(Path(args.repo), args.base, args.fallback)
    print("\n".join(msgs))
    return code


if __name__ == "__main__":
    sys.exit(main())
