from scripts.gates import g04_status_single_writer


def test_g04_status_raw_set_blocked_and_legacy_counted(tree, fake_specs):
    # spec `estates` (base_fields=True) berstatus "status", pemilik estate.identity.service:
    # pemiliknya pun wajib lewat transition(), jadi $set mentah di service.py juga diblokir.
    tree("backend/estate/identity/service.py", "u = {'$set': {'status': 'active'}}\n")
    tree(
        "backend/estate/billing/x.py",
        "u = {'$set': {'status': 'x'}}\nrepo.patch(i, {'status': 'x'}, expected_version=1, session=s)\n",
    )
    tree("backend/old.py", "a = {'$set': {'status': 1}}\nb = {'$set': {'kyc_status': 2, 'state': 3}}\n")
    r = g04_status_single_writer.check(tree.root)
    assert {(v.path, v.line) for v in r.blocking} == {
        ("backend/estate/identity/service.py", 1),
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
    msg = r.blocking[0].message
    assert "`status`" in msg and "transition()" in msg and "estate.identity.service" not in msg


def test_g04_raw_status_writers_are_transitions_and_platform_owners_only(tree, fake_specs, monkeypatch):
    from conftest import fake_spec

    from scripts.gates import common

    estate_spec = fake_specs[0]  # base_fields=True, pemilik estate.identity.service
    assert estate_spec.base_fields is True
    pd_spec = fake_spec(name="pd_x", owner="platform_data.outbox", base_fields=False, design_card="-")
    monkeypatch.setattr(common, "load_specs", lambda root: (estate_spec, pd_spec))
    raw = (
        "u = {'$set': {'status': 'done'}}\n"
        "repo.patch(i, fields={'status': 'x'}, expected_version=1, session=s)\n"
    )
    tree("backend/estate/identity/service.py", raw)  # (a) pemilik base_fields=True: diblokir
    tree("backend/platform_data/outbox.py", raw)  # (b) pemilik base_fields=False: boleh
    tree("backend/platform_data/transitions.py", raw)  # (c) transitions.py: boleh
    tree("backend/platform_data/rate.py", raw)  # (d) modul lain: diblokir
    tree("backend/estate/billing/z.py", raw)  # (d) modul lain: diblokir
    r = g04_status_single_writer.check(tree.root)
    assert sorted((v.path, v.line) for v in r.blocking) == [
        ("backend/estate/billing/z.py", 1),
        ("backend/estate/billing/z.py", 2),
        ("backend/estate/identity/service.py", 1),
        ("backend/estate/identity/service.py", 2),
        ("backend/platform_data/rate.py", 1),
        ("backend/platform_data/rate.py", 2),
    ]
    assert all("platform_data.outbox" in v.message for v in r.blocking)


def test_g04_registry_load_failure_is_blocking(tree, monkeypatch):
    from scripts.gates import common

    def boom(root):
        raise ValueError("spec rusak")

    monkeypatch.setattr(common, "load_specs", boom)
    r = g04_status_single_writer.check(tree.root)
    assert len(r.blocking) == 1 and "spec rusak" in r.blocking[0].message
