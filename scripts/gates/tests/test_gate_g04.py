from scripts.gates import g04_status_single_writer


def test_g04_status_set_only_in_owner_or_transitions(tree, fake_specs):
    # spec status "status" pemilik estate.identity.service
    tree("backend/estate/identity/service.py", "u = {'$set': {'status': 'active'}}\n")
    tree(
        "backend/estate/billing/x.py",
        "u = {'$set': {'status': 'x'}}\nrepo.patch(i, {'status': 'x'}, expected_version=1, session=s)\n",
    )
    tree("backend/old.py", "a = {'$set': {'status': 1}}\nb = {'$set': {'kyc_status': 2, 'state': 3}}\n")
    r = g04_status_single_writer.check(tree.root)
    assert {(v.path, v.line) for v in r.blocking} == {
        ("backend/estate/billing/x.py", 1),
        ("backend/estate/billing/x.py", 2),
    }
    assert r.ratchet == {"backend/old.py": 2}


def test_g04_transitions_module_exempt_and_patch_keyword(tree, fake_specs):
    tree("backend/platform_data/transitions.py", "u = {'$set': {'status': 'x', 'updated_at': n}}\n")
    tree(
        "backend/estate/billing/y.py",
        "repo.patch(i, fields={'status': 'x'}, expected_version=1, session=s)\n"
        "repo.patch(i, {'note': 'x'}, expected_version=1, session=s)\n"
        "u = {'$set': {'note': 'x', 'kyc_status': 'y'}}\n"
        "w = {'$inc': {'status': 1}}\n",
    )
    r = g04_status_single_writer.check(tree.root)
    assert [(v.path, v.line) for v in r.blocking] == [("backend/estate/billing/y.py", 1)]
    assert "status" in r.blocking[0].message and "estate.identity.service" in r.blocking[0].message


def test_g04_owner_of_other_spec_with_same_field_allowed(tree, fake_specs, monkeypatch):
    from conftest import fake_spec

    from scripts.gates import common

    specs = (*fake_specs, fake_spec(name="pd_x", owner="platform_data.outbox", design_card="-"))
    monkeypatch.setattr(common, "load_specs", lambda root: specs)
    tree("backend/platform_data/outbox.py", "u = {'$set': {'status': 'done'}}\n")
    tree("backend/platform_data/rate.py", "u = {'$set': {'status': 'done'}}\n")
    r = g04_status_single_writer.check(tree.root)
    assert [(v.path, v.line) for v in r.blocking] == [("backend/platform_data/rate.py", 1)]


def test_g04_registry_load_failure_is_blocking(tree, monkeypatch):
    from scripts.gates import common

    def boom(root):
        raise ValueError("spec rusak")

    monkeypatch.setattr(common, "load_specs", boom)
    r = g04_status_single_writer.check(tree.root)
    assert len(r.blocking) == 1 and "spec rusak" in r.blocking[0].message
