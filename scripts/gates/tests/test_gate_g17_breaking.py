import json
import subprocess

from scripts.gates import g17_openapi_breaking as g17

OK_RESP = {"200": {"description": "ok", "content": {"application/json": {"schema": {"type": "object"}}}}}
BASE_DOC = {
    "paths": {
        "/api/estate/ready": {"get": {"responses": OK_RESP}},
        "/api/manager/v1/estates/{eid}": {"get": {"responses": OK_RESP}},
    }
}
REMOVED = "path dihapus: /api/manager/v1/estates/{eid}"


def _git(repo, *args):
    subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True, text=True)


def _write(repo, rel, text):
    p = repo / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")


def _snapshot(repo, doc):
    _write(repo, g17.SNAPSHOT, json.dumps(doc, indent=2, sort_keys=True) + "\n")


def _repo(tmp_path, *, log_text=None):
    repo = tmp_path / "r"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "config", "user.email", "ci@example.invalid")
    _git(repo, "config", "user.name", "ci")
    _snapshot(repo, BASE_DOC)
    if log_text is not None:
        _write(repo, g17.openapi_diff.BREAKING_LOG, log_text)
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "basis")
    head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=repo, capture_output=True, text=True)
    base = head.stdout.strip()
    return repo, base


def _commit(repo, msg="ubah"):
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", msg)


def _drop_estate_path(repo):
    doc = json.loads(json.dumps(BASE_DOC))
    del doc["paths"]["/api/manager/v1/estates/{eid}"]
    _snapshot(repo, doc)


def test_g17_allow_reason():
    for v in (None, "", "  ", "0", "false", "FALSE", "no", "tidak", "off"):
        assert g17.openapi_diff.allow_reason(v) is None, v
    assert g17.openapi_diff.allow_reason("  ganti ke /v2\n karena X ") == "ganti ke /v2 karena X"


def test_g17_unlogged_matches_whole_change():
    lines = g17.openapi_diff.log_entries("2026-12-13", "v2", [REMOVED])
    assert lines == [f"- 2026-12-13 · v2 · {REMOVED}"]
    assert g17.openapi_diff.unlogged([REMOVED], lines) == []
    assert g17.openapi_diff.unlogged([REMOVED + "x"], lines) == [REMOVED + "x"]


def test_g17_append_log_creates_header_then_appends(tmp_path):
    p = tmp_path / "log.md"
    g17.openapi_diff.append_log(p, "2026-12-13", "v2", ["a", "b"])
    g17.openapi_diff.append_log(p, "2026-12-14", "v3", ["c"])
    text = p.read_text(encoding="utf-8")
    assert text.startswith("# ") and text.count("# ") >= 1
    assert text.endswith("- 2026-12-13 · v2 · a\n- 2026-12-13 · v2 · b\n- 2026-12-14 · v3 · c\n")


def test_g17_non_breaking_addition_passes(tmp_path):
    repo, base = _repo(tmp_path)
    doc = json.loads(json.dumps(BASE_DOC))
    doc["paths"]["/api/manager/v1/baru"] = {"get": {"responses": OK_RESP}}
    _snapshot(repo, doc)
    _commit(repo)
    code, msgs = g17.check(repo, base, None)
    assert code == 0, msgs


def test_g17_breaking_without_log_fails(tmp_path):
    repo, base = _repo(tmp_path)
    _drop_estate_path(repo)
    _commit(repo)
    code, msgs = g17.check(repo, base, None)
    assert code == 1
    assert any(REMOVED in m for m in msgs)


def test_g17_breaking_with_log_added_in_change_passes(tmp_path):
    repo, base = _repo(tmp_path)
    _drop_estate_path(repo)
    log = repo / g17.openapi_diff.BREAKING_LOG
    g17.openapi_diff.append_log(log, "2026-12-13", "pindah ke /v2", [REMOVED])
    _commit(repo)
    code, msgs = g17.check(repo, base, None)
    assert code == 0, msgs


def test_g17_uncommitted_log_counts_as_added(tmp_path):
    repo, base = _repo(tmp_path)
    _drop_estate_path(repo)
    _commit(repo)
    g17.openapi_diff.append_log(repo / g17.openapi_diff.BREAKING_LOG, "2026-12-13", "v2", [REMOVED])
    code, msgs = g17.check(repo, base, None)
    assert code == 0, msgs


def test_g17_log_line_already_at_base_does_not_count(tmp_path):
    old_line = g17.openapi_diff.log_entries("2026-01-01", "lama", [REMOVED])[0]
    repo, base = _repo(tmp_path, log_text=f"# log\n\n{old_line}\n")
    _drop_estate_path(repo)
    _commit(repo)
    code, msgs = g17.check(repo, base, None)
    assert code == 1
    assert any(REMOVED in m for m in msgs)


def test_g17_missing_snapshot_at_head_is_breaking(tmp_path):
    repo, base = _repo(tmp_path)
    (repo / g17.SNAPSHOT).unlink()
    _commit(repo)
    code, msgs = g17.check(repo, base, None)
    assert code == 1
    assert any("path dihapus: /api/estate/ready" in m for m in msgs)


def test_g17_zero_base_uses_fallback(tmp_path):
    repo, base = _repo(tmp_path)
    _git(repo, "branch", "basis-lama", base)
    _drop_estate_path(repo)
    _commit(repo)
    code, msgs = g17.check(repo, "0" * 40, "basis-lama")
    assert code == 1 and any(REMOVED in m for m in msgs)


def test_g17_unknown_base_and_no_fallback_fails_closed(tmp_path):
    repo, _ = _repo(tmp_path)
    code, msgs = g17.check(repo, "f" * 40, None)
    assert code == 1
    assert any("basis" in m for m in msgs)


def test_g17_main_exit_code(tmp_path, capsys):
    repo, base = _repo(tmp_path)
    _drop_estate_path(repo)
    _commit(repo)
    assert g17.main(["--repo", str(repo), "--base", base]) == 1
    assert REMOVED in capsys.readouterr().out


def test_g17_force_push_base_missing_and_fallback_is_head_fails_closed(tmp_path):
    """Force-push ke cabang bawaan: `before` hilang dan fallback = HEAD, jadi tidak ada pembanding."""
    repo, _ = _repo(tmp_path)
    _drop_estate_path(repo)
    _commit(repo)
    code, msgs = g17.check(repo, "f" * 40, "main")
    assert code == 1
    assert any("force-push" in m for m in msgs)


def test_g17_new_branch_equal_to_fallback_passes(tmp_path):
    repo, _ = _repo(tmp_path)
    code, msgs = g17.check(repo, "0" * 40, "main")
    assert code == 0, msgs


def test_g17_log_line_needs_date_and_reason(tmp_path):
    bads = (f"-  · {REMOVED}", f"- 2026-12-13 ·  · {REMOVED}", f"- kemarin · v2 · {REMOVED}")
    for i, bad in enumerate(bads):
        (tmp_path / str(i)).mkdir()
        repo, base = _repo(tmp_path / str(i))
        _drop_estate_path(repo)
        _write(repo, g17.openapi_diff.BREAKING_LOG, f"# log\n\n{bad}\n")
        _commit(repo)
        code, msgs = g17.check(repo, base, None)
        assert code == 1 and any(REMOVED in m for m in msgs), bad


def test_g17_editing_old_log_line_fails(tmp_path):
    old_line = g17.openapi_diff.log_entries("2026-01-01", "lama", ["perubahan lama"])[0]
    repo, base = _repo(tmp_path, log_text=f"# log\n\n{old_line}\n")
    _drop_estate_path(repo)
    new_line = g17.openapi_diff.log_entries("2026-01-01", "lama", [REMOVED])[0]
    _write(repo, g17.openapi_diff.BREAKING_LOG, f"# log\n\n{new_line}\n")
    _commit(repo)
    code, msgs = g17.check(repo, base, None)
    assert code == 1
    assert any("baris lama" in m for m in msgs)


def test_g17_header_edit_is_allowed(tmp_path):
    old_line = g17.openapi_diff.log_entries("2026-01-01", "lama", ["perubahan lama"])[0]
    repo, base = _repo(tmp_path, log_text=f"# log\n\n{old_line}\n")
    _write(repo, g17.openapi_diff.BREAKING_LOG, f"# log perubahan\n\nKeterangan baru.\n\n{old_line}\n")
    _commit(repo)
    code, msgs = g17.check(repo, base, None)
    assert code == 0, msgs


def test_g17_write_log_appends_missing_lines(tmp_path, capsys):
    repo, base = _repo(tmp_path)
    _drop_estate_path(repo)
    _commit(repo)
    argv = ["--repo", str(repo), "--base", base]
    assert g17.main([*argv, "--write-log", "0"]) == 1
    assert g17.main([*argv, "--write-log", " pindah ke  /v2 "]) == 0
    text = (repo / g17.openapi_diff.BREAKING_LOG).read_text(encoding="utf-8")
    entries = [ln for ln in text.splitlines() if ln.startswith("- ")]
    assert len(entries) == 1 and entries[0].endswith(f" · pindah ke /v2 · {REMOVED}")
    assert g17.check(repo, base, None)[0] == 0
    assert g17.main([*argv, "--write-log", "lagi"]) == 0  # tidak ada yang hilang: tidak menulis ulang
    assert (repo / g17.openapi_diff.BREAKING_LOG).read_text(encoding="utf-8") == text


def test_g17_log_line_date_must_be_real_and_reason_meaningful():
    ok = g17.openapi_diff.log_entries("2026-12-13", "pindah ke /v2", [REMOVED])
    assert g17.openapi_diff.unlogged([REMOVED], ok) == []
    for bad in (f"- 9999-99-99 · v2 · {REMOVED}", f"- 2026-02-30 · v2 · {REMOVED}",
                f"- 2026-12-13 · · · {REMOVED}", f"- 2026-12-13 · -- · {REMOVED}"):
        assert g17.openapi_diff.unlogged([REMOVED], [bad]) == [REMOVED], bad
