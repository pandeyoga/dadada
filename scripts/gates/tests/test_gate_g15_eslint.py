import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[3]


@pytest.mark.skipif(
    not (REPO / "frontend/node_modules/.bin/eslint").exists(), reason="node_modules tidak ada"
)
def test_g15_eslint_blocks_demo_import_in_live():
    probe = REPO / "frontend/src/prototype/services/live/__gate_probe__.js"
    probe.parent.mkdir(exist_ok=True)
    probe.write_text("import { useProto } from '../useStore';\nexport const x = Math.random();\n")
    try:
        p = subprocess.run(
            ["node_modules/.bin/eslint", "src/prototype/services/live/__gate_probe__.js"],
            cwd=REPO / "frontend",
            capture_output=True,
            text=True,
        )
        assert (
            p.returncode == 1
            and "no-restricted-imports" in p.stdout
            and "no-restricted-properties" in p.stdout
        )
        q = subprocess.run(
            [
                "frontend/node_modules/.bin/eslint",
                "--config",
                "frontend/eslint.config.js",
                "frontend/src/prototype/services/live/__gate_probe__.js",
            ],
            cwd=REPO,
            capture_output=True,
            text=True,
        )
        assert q.returncode == 1, "pola files harus cocok juga dari akar repo"
    finally:
        probe.unlink()
        try:
            probe.parent.rmdir()
        except OSError:
            pass
