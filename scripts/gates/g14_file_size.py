"""G14: batas ukuran berkas, lewat scripts/validate_compliance.py (akar via COMPLIANCE_ROOT)."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from scripts.gates.common import GateResult, Violation

GATE = "G14"
SCRIPT = Path(__file__).resolve().parents[1] / "validate_compliance.py"


def check(root: Path) -> GateResult:
    res = GateResult(GATE)
    env = {**os.environ, "COMPLIANCE_ROOT": str(Path(root).resolve())}
    proc = subprocess.run([sys.executable, str(SCRIPT)], env=env, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        res.blocking.append(
            Violation(GATE, "scripts/validate_compliance.py", 0, proc.stdout.strip() or proc.stderr.strip())
        )
    return res
