from conftest import ROOT, fake_spec

from scripts.gates import common, g05_collection_registry


def test_g05_raw_db_and_spec_location(tree, fake_specs):
    tree(
        "backend/estate/x.py",
        "from platform_data import collections\n"
        "collections.database()['estates']\ncollections.raw('estates')\n",
    )
    # modul tidak ada di common.spec_modules(root)
    tree("backend/estate/y.py", "S = CollectionSpec(name='z')\n")
    lines = sorted(v.line for v in g05_collection_registry.check(tree.root).blocking)
    assert lines == [1, 2, 3]  # y.py:1, x.py:2,3


def test_g05_allowed_forms(tree, fake_specs):
    tree("backend/platform_data/collections.py", "def raw(spec):\n    return database()[spec.name]\n")
    tree("backend/platform_data/registry.py", 'SPEC_MODULES: tuple[str, ...] = ("platform_data.specs",)\n')
    tree(
        "backend/platform_data/specs.py",
        "from platform_data import schema\nA = schema.CollectionSpec(name='a')\n",
    )
    tree("backend/estate/spec_modules.py", 'SPEC_MODULES = ("estate.identity.specs",)\n')
    tree("backend/estate/identity/specs.py", "B = CollectionSpec(name='estates')\n")
    tree("backend/platform_data/testing/specs.py", "def probe(n):\n    return CollectionSpec(name=n)\n")
    tree(
        "backend/estate/ok.py",
        "from platform_data import collections\nc = collections.raw(SPEC)\nd = cfg['x']\n",
    )
    assert g05_collection_registry.check(tree.root).blocking == []


def test_g05_db_subscript_and_attribute_spec_call(tree, fake_specs):
    tree(
        "backend/platform_data/thing.py", "from x import database, raw\ndb['a']\ndatabase()['b']\nraw('c')\n"
    )
    tree("backend/estate/z.py", "from platform_data import schema\nS = schema.CollectionSpec(name='z')\n")
    got = sorted((v.path, v.line) for v in g05_collection_registry.check(tree.root).blocking)
    assert got == [
        ("backend/estate/z.py", 2),
        ("backend/platform_data/thing.py", 2),
        ("backend/platform_data/thing.py", 3),
        ("backend/platform_data/thing.py", 4),
    ]


def test_g05_spec_needs_business_key_and_existing_card(tree, monkeypatch):
    no_bk = fake_spec(name="a_spec", indexes=(), design_card="-")
    no_card = fake_spec(name="b_spec", design_card="backend/estate/b/design_card.md")
    monkeypatch.setattr(common, "load_specs", lambda root: (no_bk, no_card))
    msgs = [v.message for v in g05_collection_registry.check(tree.root).blocking]
    assert len(msgs) == 2
    assert any("a_spec" in m and "unik bisnis" in m for m in msgs)
    assert any("b_spec" in m and "kartu desain" in m for m in msgs)


def test_spec_modules_reads_both_literal_lists(tree):
    assert common.spec_modules(tree.root) == frozenset()
    tree(
        "backend/platform_data/registry.py",
        'X = 1\nSPEC_MODULES: tuple[str, ...] = ("platform_data.specs",)\n',
    )
    assert common.spec_modules(tree.root) == {"platform_data.specs"}
    tree(
        "backend/estate/spec_modules.py", 'SPEC_MODULES = ("estate.identity.specs", "estate.billing.specs")\n'
    )
    assert common.spec_modules(tree.root) == {
        "platform_data.specs",
        "estate.identity.specs",
        "estate.billing.specs",
    }


def test_load_specs_without_registry_is_empty(tree):
    assert common.load_specs(tree.root) == ()


def test_load_specs_real_repo_returns_platform_specs():
    names = {s.name for s in common.load_specs(ROOT)}
    assert {"pd_idempotency_keys", "pd_outbox_events", "pd_instance_flags"} <= names
    assert len([n for n in names if n.startswith("pd_")]) == 9
