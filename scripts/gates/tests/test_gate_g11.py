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


def _model(name: str, fields: dict) -> type:
    """Kelas ber-`model_fields` ala pydantic (gerbang membaca anotasi, tanpa mengimpor pydantic)."""
    from types import SimpleNamespace

    return type(name, (), {"model_fields": {k: SimpleNamespace(annotation=a) for k, a in fields.items()}})


def test_g11_float_in_money_spec_model_is_blocking(tree, monkeypatch):
    from typing import Annotated

    from conftest import fake_spec

    from scripts.gates import common

    inner = _model("Line", {"qty": int, "rate": float | None})
    money_model = _model("Invoice", {"amount": int, "lines": list[inner], "fee": Annotated[float, "x"]})
    plain_model = _model("Stat", {"ratio": float})
    specs = (
        fake_spec(name="invoices", money=True, model=money_model),
        fake_spec(name="stats", money=False, model=plain_model),
        fake_spec(
            name="ok_money",
            money=True,
            model=_model("Ok", {"amount": int, "leaf": _model("Leaf", {"n": int})}),
        ),
    )
    monkeypatch.setattr(common, "load_specs", lambda root: specs)
    msgs = sorted(v.message for v in g11_time_money_hygiene.check(tree.root).blocking)
    assert len(msgs) == 2
    assert "invoices" in msgs[0] and "fee" in msgs[0]
    assert "invoices" in msgs[1] and "lines.rate" in msgs[1]
