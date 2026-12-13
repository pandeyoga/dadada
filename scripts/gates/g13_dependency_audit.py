"""G13: audit dependensi (pip-audit + yarn audit) dengan pengecualian bertanggal (R18).

Exit 0 lulus; 1 ada kerentanan tak dikecualikan atau pengecualian bermasalah; 2 audit tidak tersedia
(jaringan/registri/alat). Audit yang tidak tersedia tidak pernah dianggap bersih.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import date, timedelta
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
MAX_DAYS = 90
SKIP_RE = re.compile(r"^(emergentintegrations|litellm)([=<>@ ]|$)")  # sama dengan Dockerfile (paket privat)


class AuditUnavailable(RuntimeError):
    pass


def filter_requirements(text: str) -> str:
    return "".join(ln + "\n" for ln in text.splitlines() if not SKIP_RE.match(ln))


def evaluate(findings: list[dict], exceptions: list[dict], today: date) -> list[str]:
    """Daftar masalah; kosong bila lulus. Temuan cocok dengan pengecualian lewat `id` atau `aliases`."""
    msgs: list[str] = []
    live = {}
    for ex in exceptions:
        try:
            exp = date.fromisoformat(ex["expires"])
        except (KeyError, ValueError):
            msgs.append(f"pengecualian {ex.get('id')} tanpa expires YYYY-MM-DD yang sah")
            continue
        if exp < today:
            msgs.append(f"pengecualian {ex['id']} ({ex.get('package')}) kedaluwarsa pada {ex['expires']}")
            continue
        if exp > today + timedelta(days=MAX_DAYS):
            msgs.append(
                f"pengecualian {ex['id']} ({ex.get('package')}) melebihi {MAX_DAYS} hari: {ex['expires']}"
            )
            continue
        live[(ex["id"], ex.get("package"))] = ex
    waived = {k for k in live}
    for f in findings:
        ids = {f["id"], *f.get("aliases", [])}
        if not any((i, f["package"]) in waived for i in ids):
            msgs.append(f"{f['id']} ({f['package']}) belum dikecualikan")
    return msgs


def parse_yarn_audit(out: str) -> list[dict]:
    """Baca keluaran `yarn audit --json` (satu JSON per baris). Tanpa `auditSummary` = audit gagal."""
    findings: dict[tuple[str, str], dict] = {}
    summary = False
    errors: list[str] = []
    for ln in out.splitlines():
        ln = ln.strip()
        if not ln.startswith("{"):
            continue
        try:
            d = json.loads(ln)
        except ValueError:
            continue
        if d.get("type") == "auditSummary":
            summary = True
        elif d.get("type") == "error":
            errors.append(str(d.get("data"))[:200])
        elif d.get("type") == "auditAdvisory":
            a = d["data"]["advisory"]
            fid = a.get("github_advisory_id") or str(a.get("id"))
            findings[(fid, a["module_name"])] = {"id": fid, "package": a["module_name"]}
    if not summary:
        why = errors[0] if errors else "tanpa ringkasan audit"
        raise AuditUnavailable(f"audit tidak tersedia: yarn audit gagal ({why})")
    return sorted(findings.values(), key=lambda f: (f["package"], f["id"]))


def audit_python(req: Path) -> list[dict]:
    exe = shutil.which("pip-audit")
    cmd = [exe] if exe else [sys.executable, "-m", "pip_audit"]
    if not exe and subprocess.run([*cmd, "--version"], capture_output=True).returncode != 0:  # noqa: S603
        raise AuditUnavailable("audit tidak tersedia: pip-audit belum terpasang (pip install pip-audit)")
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td) / "requirements.txt"
        tmp.write_text(filter_requirements(req.read_text(encoding="utf-8")), encoding="utf-8")
        p = subprocess.run([*cmd, "-r", str(tmp), "--format", "json"], capture_output=True, text=True)  # noqa: S603
    try:
        data = json.loads(p.stdout)
    except ValueError:
        raise AuditUnavailable(
            f"audit tidak tersedia: pip-audit gagal (exit {p.returncode}): {p.stderr.strip()[-300:]}"
        ) from None
    deps = data.get("dependencies", [])
    skipped = [f"{d.get('name')} ({d['skip_reason']})" for d in deps if d.get("skip_reason")]
    if skipped:  # paket yang dilewati tidak teraudit: jangan dianggap bersih
        why = "; ".join(skipped)[:500]
        raise AuditUnavailable(f"audit tidak tersedia: pip-audit melewati {len(skipped)} paket: {why}")
    out = []
    for dep in deps:
        for v in dep.get("vulns", []):
            out.append({"id": v["id"], "package": dep["name"], "aliases": v.get("aliases", [])})
    return out


def audit_frontend(folder: Path) -> list[dict]:
    if not shutil.which("yarn"):
        raise AuditUnavailable("audit tidak tersedia: yarn tidak ada di PATH")
    p = subprocess.run(  # noqa: S603
        ["yarn", "audit", "--groups", "dependencies", "--level", "high", "--json"],  # noqa: S607
        cwd=folder,
        capture_output=True,
        text=True,
        timeout=600,
    )
    return parse_yarn_audit(p.stdout)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--python", required=True)
    ap.add_argument("--frontend")
    ap.add_argument("--exceptions", default="quality/audit-exceptions.json")
    ap.add_argument("--today")
    a = ap.parse_args(argv)
    today = date.fromisoformat(a.today) if a.today else date.today()
    exc_path = Path(a.exceptions)
    exceptions = json.loads(exc_path.read_text(encoding="utf-8")) if exc_path.exists() else []
    try:
        findings = audit_python(Path(a.python))
        if a.frontend:
            findings += audit_frontend(Path(a.frontend))
    except (AuditUnavailable, subprocess.TimeoutExpired) as e:
        print(f"G13 GAGAL: {e}")
        return 2
    msgs = evaluate(findings, exceptions, today)
    for m in msgs:
        print(f"G13: {m}")
    print(f"G13: {len(findings)} temuan, {len(exceptions)} pengecualian, {len(msgs)} masalah")
    return 1 if msgs else 0


if __name__ == "__main__":
    sys.exit(main())
