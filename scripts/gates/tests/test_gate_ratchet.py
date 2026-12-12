import json

import pytest

from scripts.gates import ratchet, run


def test_ratchet_rules(tmp_path):
    base = {"G1": {"a.py": 2}}
    assert ratchet.compare(base, {"G1": {"a.py": 3}})  # naik -> pesan
    assert ratchet.compare(base, {"G1": {"a.py": 2, "b.py": 1}})  # berkas baru -> pesan
    assert "perbarui baseline" in ratchet.compare(base, {"G1": {"a.py": 1}})[0]
    assert ratchet.compare(base, {"G1": {"a.py": 2}}) == []
    p = tmp_path / "b.json"
    p.write_text(json.dumps(base))
    log = tmp_path / "log.md"
    with pytest.raises(SystemExit):
        ratchet.write(p, log, {"G1": {"a.py": 3}}, allow_reason=None)
    ratchet.write(p, log, {"G1": {"a.py": 3}}, allow_reason="uji")  # alasan -> tertulis + log
    assert json.loads(p.read_text()) == {"G1": {"a.py": 3}} and "uji" in log.read_text()
    ratchet.write(
        p, log, {"G1": {"a.py": 3}, "G9": {"c.py": 4}}, allow_reason=None
    )  # gerbang baru: baseline awal
    assert "baseline awal" in log.read_text()


def test_ratchet_files_restricts_baseline(tmp_path):
    base = {"G1": {"a.py": 2, "b.py": 5}}
    assert ratchet.restrict(base, {"a.py"}) == {"G1": {"a.py": 2}}
    assert (
        ratchet.compare(ratchet.restrict(base, {"a.py"}), {"G1": {"a.py": 2}}) == []
    )  # b.py tidak terbaca "turun"
    with pytest.raises(SystemExit) as e:
        run.main(["--write-baseline", "--files", "a.py", "--root", str(tmp_path)])
    assert e.value.code == 2


def test_run_end_to_end(tree, capsys):
    tree("backend/routers/a_router.py", "from db import db\n")
    assert run.main(["--root", str(tree.root)]) == 1  # berkas baru melanggar tanpa baseline
    assert run.main(["--write-baseline", "--root", str(tree.root)]) == 0
    assert json.loads((tree.root / "quality/ratchet-baseline.json").read_text())["G1"] == {
        "backend/routers/a_router.py": 1
    }
    assert run.main(["--root", str(tree.root)]) == 0
    assert capsys.readouterr().out.strip().endswith("GERBANG LULUS")
    tree("backend/routers/a_router.py", "from db import db\nimport db as d2\n")
    assert run.main(["--root", str(tree.root)]) == 1
    assert capsys.readouterr().out.strip().endswith("GERBANG GAGAL")
