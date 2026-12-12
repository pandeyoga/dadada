from scripts.gates import g07_no_insecure_random


def test_g07_random_module(tree):
    tree("backend/platform_data/a.py", "import random\n")
    tree("backend/old.py", "from random import choice\n")
    r = g07_no_insecure_random.check(tree.root)
    assert [v.path for v in r.blocking] == ["backend/platform_data/a.py"] and r.ratchet == {
        "backend/old.py": 1
    }


def test_g07_secrets_is_fine(tree):
    tree("backend/estate/a.py", "import secrets\n")
    r = g07_no_insecure_random.check(tree.root)
    assert r.blocking == [] and r.ratchet == {}
