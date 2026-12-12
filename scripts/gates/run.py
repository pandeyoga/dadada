"""Penjalan gerbang statis: python3 scripts/gates/run.py [--only G1,G2] [--files P ...] [--root DIR]."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from scripts.gates import (  # noqa: E402
    common,  # noqa: E402
    g01_router_no_db,
    g02_estate_boundary,
    g03_legacy_touch_estate,
    g04_status_single_writer,
    g05_collection_registry,
    g06_secret_defaults,
    g07_no_insecure_random,
    g08_no_raw_body_set,
    g11_time_money_hygiene,
    g14_file_size,
    g15_prototype_quarantine,
    g18_design_card,
    g19_adapter_allowlist,
    ratchet,
)

GATES = [
    g01_router_no_db,
    g02_estate_boundary,
    g03_legacy_touch_estate,
    g04_status_single_writer,
    g05_collection_registry,
    g06_secret_defaults,
    g07_no_insecure_random,
    g08_no_raw_body_set,
    g11_time_money_hygiene,
    g14_file_size,
    g15_prototype_quarantine,
    g18_design_card,
    g19_adapter_allowlist,
]


def _norm(root: Path, f: str) -> str:
    p = Path(f)
    if p.is_absolute():
        try:
            return p.resolve().relative_to(root.resolve()).as_posix()
        except ValueError:
            return p.as_posix()
    return p.as_posix().removeprefix("./")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="run.py")
    ap.add_argument("--only", default="")
    ap.add_argument("--files", nargs="+", default=None)
    ap.add_argument("--write-baseline", action="store_true")
    ap.add_argument("--root", default=str(REPO))
    a = ap.parse_args(argv)
    if a.write_baseline and a.files:
        print("--write-baseline tidak boleh bersamaan dengan --files", file=sys.stderr)
        raise SystemExit(2)
    root = Path(a.root)
    only = {g.strip() for g in a.only.split(",") if g.strip()}
    unknown = only - {g.GATE for g in GATES}
    if unknown:
        print(f"id gerbang tidak dikenal: {', '.join(sorted(unknown))}", file=sys.stderr)
        raise SystemExit(2)
    files = {_norm(root, f) for f in a.files} if a.files else None
    base_path, log_path = root / "quality/ratchet-baseline.json", root / "quality/ratchet-log.md"

    blocking, current = [], {}
    common.PARSE_ERRORS.clear()
    for g in GATES:
        if only and g.GATE not in only:
            continue
        r = g.check(root)
        blocking += r.blocking
        current[g.GATE] = dict(r.ratchet)
    seen = set()
    for pth, line in common.PARSE_ERRORS:
        key = (_norm(root, str(pth)), line)
        if key not in seen:
            seen.add(key)
            blocking.append(common.Violation("PARSE", key[0], line, "berkas tidak bisa di-parse"))
    baseline = ratchet.load(base_path)
    if only:
        baseline = {k: v for k, v in baseline.items() if k in only}
    if files is not None:
        blocking = [v for v in blocking if v.path in files]
        current = ratchet.restrict(current, files)
        baseline = ratchet.restrict(baseline, files)

    msgs: list[str] = []
    if a.write_baseline:
        ratchet.write(base_path, log_path, current, ratchet.reason_from_env())
        print(f"baseline ditulis: {base_path}")
    else:
        msgs = ratchet.compare(baseline, current)
    for v in blocking:
        print(f"{v.path}:{v.line} [{v.gate}] {v.message}")
    for m in msgs:
        print(m)
    ok = not blocking and not msgs
    print("GERBANG LULUS" if ok else "GERBANG GAGAL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
