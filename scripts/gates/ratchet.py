"""Ratchet: angka pelanggaran legacy hanya boleh turun."""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path

ENV_REASON = "RATCHET_ALLOW_INCREASE"


def restrict(data: dict, paths: set[str]) -> dict:
    return {g: {f: n for f, n in files.items() if f in paths} for g, files in data.items()}


def compare(baseline: dict, current: dict) -> list[str]:
    msgs: list[str] = []
    for gate in sorted(set(baseline) | set(current)):
        base, cur = baseline.get(gate, {}), current.get(gate, {})
        for f in sorted(set(base) | set(cur)):
            old, new = base.get(f), cur.get(f, 0)
            if old is None:
                msgs.append(f"{f} [{gate}] berkas baru melanggar ({new}); ratchet tidak boleh naik")
            elif new > old:
                msgs.append(f"{f} [{gate}] naik {old}->{new}; ratchet tidak boleh naik")
            elif new < old:
                msgs.append(f"{f} [{gate}] turun {old}->{new}; perbarui baseline (--write-baseline)")
    return msgs


def load(path: Path) -> dict:
    p = Path(path)
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def write(path: Path, log_path: Path, current: dict, allow_reason: str | None) -> None:
    baseline = load(path)
    lines: list[str] = []
    today = datetime.now(timezone.utc).date().isoformat()
    denied: list[str] = []
    for gate, cur in current.items():
        if gate not in baseline:
            lines += [f"- {today} {gate} {f} -→{n}: baseline awal" for f, n in sorted(cur.items())]
            continue
        base = baseline[gate]
        for f in sorted(set(base) | set(cur)):
            old, new = base.get(f, 0), cur.get(f, 0)
            if new > old:
                if not allow_reason:
                    denied.append(f"{f} [{gate}] {old}->{new}")
                    continue
                lines.append(f"- {today} {gate} {f} {old}→{new}: {allow_reason}")
            elif new < old:
                lines.append(f"- {today} {gate} {f} {old}→{new}: turun")
    if denied:
        raise SystemExit(f"ratchet naik tanpa alasan (set {ENV_REASON}): " + "; ".join(denied))
    out = dict(baseline)
    for gate, cur in current.items():
        out[gate] = {f: n for f, n in sorted(cur.items()) if n}
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(out, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    if lines:
        lp = Path(log_path)
        lp.parent.mkdir(parents=True, exist_ok=True)
        old_log = lp.read_text(encoding="utf-8") if lp.exists() else "# Log ratchet\n\n"
        lp.write_text(old_log + "\n".join(lines) + "\n", encoding="utf-8")


def reason_from_env() -> str | None:
    return os.environ.get(ENV_REASON) or None
