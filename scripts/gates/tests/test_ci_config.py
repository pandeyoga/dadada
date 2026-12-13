import json
import re
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[3]


def test_ci_jobs_and_replica_set():
    ci = yaml.safe_load((REPO / ".github/workflows/ci.yml").read_text())
    jobs = {"static", "backend-tests", "legacy-standalone", "frontend", "security", "contract"}
    assert set(ci["jobs"]) == jobs
    text = (REPO / ".github/workflows/ci.yml").read_text()
    assert text.count("--replSet rs0") == 2 and "enableTestCommands=1" in text and "mongo_rs_init.py" in text
    sa = ci["jobs"]["legacy-standalone"]
    assert "replSet" not in json.dumps(sa) and "tests_estate_standalone" in json.dumps(sa)
    assert '"3.11"' in text or "'3.11'" in text
    runs = [s.get("run", "") for j in ci["jobs"].values() for s in j["steps"]]
    for line in (ln for r in runs for ln in r.splitlines() if "pytest" in ln):  # satu suite per proses
        assert len(re.findall(r"\btests_[a-z_]+\b(?!/)", line)) <= 1, line
    for name in ("backend-tests", "contract"):  # deps sebelum rs_init
        steps = [s.get("run", "") for s in ci["jobs"][name]["steps"]]
        i_deps = next(i for i, r in enumerate(steps) if "install_backend_deps.sh" in r)
        assert i_deps < next(i for i, r in enumerate(steps) if "mongo_rs_init.py" in r)
    assert any("DISABLE_ESLINT_PLUGIN=true" in r and "yarn build" in r for r in runs)
    contract = ci["jobs"]["contract"]["steps"]  # G17 breaking: riwayat penuh + basis PR/push
    assert contract[0]["uses"].startswith("actions/checkout") and contract[0]["with"]["fetch-depth"] == 0
    g17 = next(s for s in contract if "g17_openapi_breaking.py" in s.get("run", ""))
    assert "pull_request.base.sha" in g17["env"]["BASE_SHA"] and "event.before" in g17["env"]["BASE_SHA"]
    assert "--fallback" in g17["run"]
    base_sha = g17["env"]["BASE_SHA"]  # push cabang fitur: kosong, jadi dibanding cabang bawaan
    assert "github.ref_name == github.event.repository.default_branch && github.event.before" in base_sha
    group = ci["concurrency"]["group"]  # tiap run cabang bawaan punya grup sendiri: tak dibatalkan/diganti
    assert "default_branch" in group and "github.run_id" in group


def test_precommit_and_codeowners():
    pc = yaml.safe_load((REPO / ".pre-commit-config.yaml").read_text())
    ids = {h["id"] for r in pc["repos"] for h in r["hooks"]}
    assert ids == {"ruff", "gates-fast", "gitleaks-staged", "file-size", "eslint-live"}
    ruff_hook = next(h for r in pc["repos"] for h in r["hooks"] if h["id"] == "ruff")
    assert re.search(ruff_hook["files"], "backend/platform_data/x.py")
    assert not re.search(ruff_hook["files"], "backend/server.py")
    owners = (REPO / ".github/CODEOWNERS").read_text()
    for p in ("/quality/", "/docs/adr/", "/backend/platform_data/", "/backend/estate/**/models.py",
              "/backend/estate/adapters/", "/backend/estate/public_api.py"):
        assert p in owners
    guarded = {ln.split()[0] for ln in owners.splitlines() if ln.strip() and not ln.startswith("#")}
    for p in ("/.github/", "/scripts/gates/", "/.gitleaks.toml", "/.gitleaksignore", "/deploy/",
              "/backend/estate_refs.py", "/backend/tenant_data.py", "/backend/estate/api/deps.py"):
        assert p in guarded, p  # gerbang, pindai rahasia, deploy, dan penjaga batas estate-legacy
