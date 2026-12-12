from scripts.gates import g19_adapter_allowlist


def test_g19_adapter_modules_and_collections_must_be_listed(tree):
    tree("backend/estate/adapters/ALLOWLIST", "module db\ncollection projects\n")
    tree(
        "backend/estate/adapters/units.py",
        "from db import db\nimport rbac\nasync def f(n):\n    await db.projects.find_one({})\n"
        "    await db.units.find_one({})\n    await db[n].find_one({})\n",
    )
    lines = sorted(v.line for v in g19_adapter_allowlist.check(tree.root).blocking)
    assert lines == [2, 5, 6]  # rbac tak terdaftar, units tak terdaftar, nama dinamis


def test_g19_get_collection_literal_checked(tree):
    tree("backend/estate/adapters/ALLOWLIST", "# kosong\ncollection projects\n")
    tree("backend/estate/adapters/a.py", "def f(db):\n    pass\nfrom db import db\n")
    tree(
        "backend/estate/adapters/b.py",
        'from platform_data import x\ndb.get_collection("projects")\ndb.get_collection("units")\n',
    )
    got = [(v.path, v.line) for v in g19_adapter_allowlist.check(tree.root).blocking]
    assert ("backend/estate/adapters/b.py", 3) in got and ("backend/estate/adapters/b.py", 2) not in got
