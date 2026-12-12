from scripts.gates import g02_estate_boundary


def test_g02_estate_cannot_import_legacy_platform_cannot_import_estate(tree):
    tree("backend/estate/identity/service.py", "import rbac\nfrom platform_data import repo\n")
    tree("backend/estate/adapters/units.py", "from db import db\n")  # adapter: urusan G19
    tree("backend/platform_data/x.py", "from estate import public_api\nfrom db import db\n")
    tree("backend/platform_data/collections.py", "def f():\n    from db import db\n")
    msgs = {(v.path, v.line) for v in g02_estate_boundary.check(tree.root).blocking}
    assert msgs == {
        ("backend/estate/identity/service.py", 1),
        ("backend/platform_data/x.py", 1),
        ("backend/platform_data/x.py", 2),
    }


def test_g02_relative_imports_resolve_inside_package(tree):
    tree("backend/estate/identity/__init__.py", "from . import models\nfrom ..api import deps\n")
    assert g02_estate_boundary.check(tree.root).blocking == []
