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


def _blocked(tree, code, rel="backend/estate/api/x_v1.py"):
    tree(rel, code)
    return g01_router_no_db.check(tree.root).blocking


def test_alias_import_of_db_flagged(tree):
    assert _blocked(tree, "from db import db as _d\n")
    assert _blocked(tree, "import db as _d\n")


def test_attribute_access_after_package_import(tree):
    assert _blocked(tree, "import platform_data\nx = platform_data.repo.scoped\n")
    assert _blocked(tree, "import platform_data as pd\nx = pd.collections.raw\n")
    assert _blocked(tree, "from platform_data import repo as r\n")
    assert not _blocked(tree, "import platform_data\nx = platform_data.schema.ActorRef\n")


def test_dynamic_import_flagged(tree):
    assert _blocked(tree, "import importlib\nm = importlib.import_module('db')\n")
    assert _blocked(tree, "m = __import__('motor.motor_asyncio')\n")
    assert _blocked(tree, "import importlib\nm = importlib.import_module(name)\n")
    assert _blocked(tree, "from importlib import import_module as im\nm = im('platform_data.repo')\n")
    assert not _blocked(tree, "import importlib\nm = importlib.import_module('json')\n")


def test_pymongo_motor_bson_imports_flagged(tree):
    assert _blocked(tree, "import pymongo\n")
    assert _blocked(tree, "import motor.motor_asyncio\n")
    assert _blocked(tree, "from bson import ObjectId\n")
    assert _blocked(tree, "import bson.json_util\n")


def test_subscript_on_db_flagged(tree):
    assert _blocked(tree, "from db import db\nasync def f():\n    return await db['units'].find_one({})\n")
    assert _blocked(tree, "import db\nx = db['units']\n")


def test_dynamic_import_counted_in_legacy_ratchet(tree):
    tree("backend/routers/a_router.py", "import importlib\nm = importlib.import_module('db')\n")
    r = g01_router_no_db.check(tree.root)
    assert r.ratchet == {"backend/routers/a_router.py": 1}
