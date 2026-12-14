from scripts.gates import g03_legacy_touch_estate


def test_g03_only_public_api_and_only_allowed_importers(tree):
    tree("backend/server.py", "from estate import public_api\n")
    tree(
        "backend/foo.py",
        "import estate.public_api\nfrom estate.identity import service\nimport platform_data.repo\n",
    )
    v = g03_legacy_touch_estate.check(tree.root).blocking
    assert {(x.path, x.line) for x in v} == {
        ("backend/foo.py", 1),
        ("backend/foo.py", 2),
        ("backend/foo.py", 3),
    }


def test_g03_handover_engine_may_import_public_api_only(tree):
    tree("backend/handover_engine.py", "from estate import public_api\n")
    assert g03_legacy_touch_estate.check(tree.root).blocking == []
    tree("backend/handover_engine.py", "from estate.identity import service\n")
    v = g03_legacy_touch_estate.check(tree.root).blocking
    assert [(x.path, x.line) for x in v] == [("backend/handover_engine.py", 1)]


def test_g03_ignores_estate_itself_and_tests(tree):
    tree("backend/estate/x.py", "import platform_data\n")
    tree("backend/tests_estate/t.py", "from estate import public_api\n")
    assert g03_legacy_touch_estate.check(tree.root).blocking == []
