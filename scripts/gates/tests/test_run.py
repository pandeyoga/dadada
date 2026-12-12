import json

import pytest

from scripts.gates import run


def _baseline(tree, data):
    tree("quality/ratchet-baseline.json", json.dumps(data))


def test_unknown_only_id_exits_2(tree, capsys):
    with pytest.raises(SystemExit) as e:
        run.main(["--only", "G99", "--root", str(tree.root)])
    assert e.value.code == 2
    assert "G99" in capsys.readouterr().err


def test_syntax_error_is_blocking_and_other_files_still_checked(tree, capsys):
    tree("backend/broken.py", "def f(:\n")
    tree("backend/foo.py", "import estate.identity\n")
    assert run.main(["--root", str(tree.root)]) == 1
    out = capsys.readouterr().out
    assert "backend/broken.py:1" in out and "tidak bisa di-parse" in out
    assert "backend/foo.py:1 [G3]" in out
    assert out.strip().endswith("GERBANG GAGAL")


def test_undecodable_file_is_blocking(tree, capsys):
    (tree.root / "backend").mkdir()
    (tree.root / "backend/bad.py").write_bytes(b"x = '\xff\xfe'\n")
    assert run.main(["--root", str(tree.root)]) == 1
    assert "backend/bad.py" in capsys.readouterr().out


def test_files_ignores_untouched_baseline_entries(tree, capsys):
    tree("backend/routers/a.py", "from db import db\n")
    tree("backend/routers/b.py", "from db import db\n")
    _baseline(tree, {"G1": {"backend/routers/a.py": 1, "backend/routers/b.py": 5}})
    assert run.main(["--files", "backend/routers/a.py", "--root", str(tree.root)]) == 0
    assert capsys.readouterr().out.strip().endswith("GERBANG LULUS")


def test_files_fails_when_selected_file_rises(tree, capsys):
    tree("backend/routers/a.py", "from db import db\nimport db as d2\n")
    tree("backend/routers/b.py", "from db import db\n")
    _baseline(tree, {"G1": {"backend/routers/a.py": 1, "backend/routers/b.py": 1}})
    assert run.main(["--files", "backend/routers/a.py", "--root", str(tree.root)]) == 1
    assert capsys.readouterr().out.strip().endswith("GERBANG GAGAL")
