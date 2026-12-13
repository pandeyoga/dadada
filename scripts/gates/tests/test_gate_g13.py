import json
import subprocess
from datetime import date, timedelta

from scripts.gates import g13_dependency_audit as g13

EX = [{"id": "GHSA-1", "package": "a", "expires": "2027-02-01", "reason": "r"}]
F = [{"id": "GHSA-1", "package": "a"}, {"id": "GHSA-2", "package": "b"}]


def test_g13_evaluate():
    assert g13.evaluate(F, EX, date(2027, 1, 1)) == ["GHSA-2 (b) belum dikecualikan"]
    assert any("kedaluwarsa" in m for m in g13.evaluate(F[:1], EX, date(2027, 3, 1)))


def test_g13_exception_over_90_days_rejected():
    far = [{"id": "X", "package": "a", "expires": "2027-12-31", "reason": "r"}]
    assert any("90 hari" in m for m in g13.evaluate([], far, date(2027, 1, 1)))


def test_g13_unused_exception_still_checked_for_expiry():
    assert any("kedaluwarsa" in m for m in g13.evaluate([], EX, date(2027, 3, 1)))


def test_g13_filter_requirements():
    text = "fastapi==1\nemergentintegrations==0.1\nlitellm>=1\n# c\nlitellm\nrequests==2\n"
    assert g13.filter_requirements(text) == "fastapi==1\n# c\nrequests==2\n"


def test_g13_parse_yarn_audit_lines():
    adv = {
        "type": "auditAdvisory",
        "data": {"advisory": {"github_advisory_id": "GHSA-x", "module_name": "m", "severity": "high"}},
    }
    out = json.dumps(adv) + "\n" + json.dumps({"type": "auditSummary", "data": {}}) + "\n"
    assert g13.parse_yarn_audit(out) == [{"id": "GHSA-x", "package": "m"}]


def test_g13_yarn_audit_unavailable_is_not_clean():
    out = json.dumps({"type": "error", "data": "Auditing packages failed"}) + "\n"
    try:
        g13.parse_yarn_audit(out)
    except g13.AuditUnavailable as e:
        assert "audit tidak tersedia" in str(e)
    else:
        raise AssertionError("harus gagal bila audit tidak tersedia")


def test_g13_main_expired_exception_exits_1(tmp_path, monkeypatch, capsys):
    ex = tmp_path / "ex.json"
    ex.write_text(
        json.dumps(
            [
                {
                    "id": "G",
                    "package": "p",
                    "expires": (date.today() - timedelta(days=1)).isoformat(),
                    "reason": "r",
                }
            ]
        )
    )
    monkeypatch.setattr(g13, "audit_python", lambda req: [])
    assert g13.main(["--python", "backend/requirements.txt", "--exceptions", str(ex)]) == 1
    assert "kedaluwarsa" in capsys.readouterr().out


def test_g13_main_audit_unavailable_exits_nonzero(monkeypatch, capsys):
    def boom(req):
        raise g13.AuditUnavailable("audit tidak tersedia: uji")

    monkeypatch.setattr(g13, "audit_python", boom)
    assert (
        g13.main(["--python", "backend/requirements.txt", "--exceptions", "quality/audit-exceptions.json"])
        == 2
    )
    assert "audit tidak tersedia" in capsys.readouterr().out


def test_g13_pip_audit_skipped_dependency_is_not_clean(tmp_path, monkeypatch, capsys):
    """Paket yang dilewati pip-audit (`skip_reason`) tidak teraudit: exit 2, bukan dianggap bersih."""
    report = {
        "dependencies": [
            {"name": "aman", "version": "1.0", "vulns": []},
            {"name": "paket-x", "skip_reason": "Dependency not found on PyPI and could not be audited"},
        ],
        "fixes": [],
    }

    def fake_run(cmd, **kw):
        return subprocess.CompletedProcess(cmd, 0, stdout=json.dumps(report), stderr="")

    ex = tmp_path / "ex.json"
    ex.write_text("[]")
    monkeypatch.setattr(g13.shutil, "which", lambda name: f"/usr/bin/{name}")
    monkeypatch.setattr(g13.subprocess, "run", fake_run)
    req = str(g13.REPO / "backend/requirements.txt")
    assert g13.main(["--python", req, "--exceptions", str(ex)]) == 2
    out = capsys.readouterr().out
    assert "audit tidak tersedia" in out and "paket-x" in out and "aman" not in out
