from scripts.gates import g01_router_no_db


def test_g01_counts_legacy_and_blocks_estate_api(tree):
    tree(
        "backend/routers/a_router.py",
        "from db import db\nasync def f():\n    return await db.users.find_one({})\n",
    )
    tree("backend/estate/api/x_v1.py", "from platform_data import repo\n")
    tree("backend/estate/api/ok_v1.py", "from platform_data import schema\n")
    r = g01_router_no_db.check(tree.root)
    assert r.ratchet == {"backend/routers/a_router.py": 2}  # 1 impor + 1 pemakaian db.<attr>
    assert [v.path for v in r.blocking] == [
        "backend/estate/api/x_v1.py"
    ]  # repo/collections dilarang di router


def test_g01_absent_dirs_are_clean(tree):
    r = g01_router_no_db.check(tree.root)
    assert r.ratchet == {} and r.blocking == []
