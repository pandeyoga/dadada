from scripts.gates import g11_time_money_hygiene


def test_g11_time_and_money(tree):
    tree(
        "backend/platform_data/t.py",
        "from datetime import datetime, date\n"
        "a = datetime.utcnow()\nb = date.today()\nc = datetime.now()\nd = datetime.now(UTC)\n",
    )
    tree("backend/estate/billing/calc.py", "x = round(1.5)\nclass M:\n    amount: float\n")
    tree("backend/old.py", "import datetime as dt\nx = dt.datetime.utcnow()\n")
    r = g11_time_money_hygiene.check(tree.root)
    assert {(v.path, v.line) for v in r.blocking} == {
        ("backend/platform_data/t.py", 2),
        ("backend/platform_data/t.py", 3),
        ("backend/platform_data/t.py", 4),
        ("backend/estate/billing/calc.py", 1),
        ("backend/estate/billing/calc.py", 3),
    }
    assert r.ratchet == {"backend/old.py": 1}


def test_g11_round_outside_money_paths_ok(tree):
    tree("backend/estate/other.py", "x = round(1.5)\nclass M:\n    ratio: float\n")
    assert g11_time_money_hygiene.check(tree.root).blocking == []


def test_g11_aliases_and_none_tz(tree):
    tree(
        "backend/estate/a.py",
        "from datetime import datetime as D, date as Z\nimport datetime as dtm\n"
        "a = D.now()\nb = Z.today()\nc = dtm.datetime.now()\nd = D.now(None)\ne = D.now(tz=None)\n"
        "f = D.now(tz=UTC)\ng = D.now(UTC)\nh = dtm.date.today()\n",
    )
    r = g11_time_money_hygiene.check(tree.root)
    assert [v.line for v in r.blocking] == [3, 4, 5, 6, 7, 10]


def test_g11_legacy_keeps_narrow_matcher(tree):
    src = (
        "from datetime import datetime as D\nimport datetime as dtm\n"
        "a = D.now()\nb = D.now(None)\nc = dtm.datetime.utcnow()\n"
    )
    tree("backend/estate/n.py", src)
    tree("backend/old.py", src)
    r = g11_time_money_hygiene.check(tree.root)
    assert [v.line for v in r.blocking] == [3, 4, 5]  # kode baru: alias + None-tz diblokir
    assert r.ratchet == {"backend/old.py": 1}  # legacy: hanya utcnow literal
