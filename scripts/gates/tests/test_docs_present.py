"""Dokumen aturan (Task 19, F2 Task 16).

AGENTS.md, CLAUDE.md, docs/engineering, semua ADR, runbook pilot F2, dan dokumen bukti F2.
"""

import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]

ADR_TITLES = {
    1: "Tenancy", 2: "Replica set", 3: "Ledger kawasan", 4: "Tanggal bisnis", 5: "Uang", 6: "Satu penulis",
    7: "Skema dulu", 8: "Batas estate", 9: "Idempotensi", 10: "Auth aplikasi penghuni", 11: "Demo vs live",
    12: "Alat data legacy", 13: "Estate opsional", 14: "CSRF estate",
    15: "Perubahan legacy F2", 16: "CSRF legacy", 17: "Restore mode ganti",
    18: "Kiriman ulang", 19: "Nomor yang lead-nya sudah dihapus", 20: "Kontak WA yang lead-nya dihapus",
    21: "\"Jadikan lead semua\"",
}


def test_adrs_complete():
    files = sorted((REPO / "docs/adr").glob("0*.md"))
    assert len(files) == len(ADR_TITLES)
    for n, f in enumerate(files, 1):
        t = f.read_text()
        assert t.startswith(f"# {n:04d}. {ADR_TITLES[n]}")
        for h in ("## Status", "## Konteks", "## Keputusan", "## Akibat", "## Gerbang"):
            assert h in t, (f, h)


def test_adr_0012_closed_list_and_deviation():
    t = next((REPO / "docs/adr").glob("0012-*.md")).read_text()
    for p in ("estate_refs.py", "tenant_data.py", "data_mgmt_full_schema.py", "data_mgmt_full_session.py",
              "data_mgmt_purge.py", "data_mgmt_backup.py", "data_mgmt_router.py", "data_mgmt_full_router.py",
              "customers_router.py", "projects_router.py", "deals_router.py", "leads_router.py",
              "force_delete.py", "data_mgmt_import.py", "§5.4", "DD-27"):
        assert p in t, p


def test_agents_and_claude():
    a = (REPO / "AGENTS.md").read_text()
    assert [ln for ln in a.splitlines() if re.match(r"^## [1-7]\. ", ln)].__len__() == 7
    assert (REPO / "CLAUDE.md").read_text().splitlines()[0] == "@AGENTS.md"


def test_engineering_docs_and_runbooks():
    for p in ("data-layer", "money", "time", "tenancy-and-authz", "outbox-and-idempotency", "testing",
              "demo-vs-live", "design-card-template", "runbooks/t0-replica-set", "runbooks/restore",
              "runbooks/outbox-failure", "runbooks/dq-findings", "runbooks/personal-data-incident",
              "runbooks/estate-f2-pilot", "f2-follow-ups"):
        assert (REPO / f"docs/engineering/{p}.md").stat().st_size > 400, p
    assert "3×24 jam" in (REPO / "docs/engineering/runbooks/personal-data-incident.md").read_text()
    assert "t0_check" in (REPO / "docs/engineering/runbooks/t0-replica-set.md").read_text()


F2_SECRETS = ("APP_TOKEN_SECRET", "ESTATE_FIELD_KEY")


def test_f2_agents_map_and_adr_index():
    a = (REPO / "AGENTS.md").read_text()
    assert "0001–0021" in a
    for p in ("resident_auth_v1", "resident_v1", "manager_setup_v1", "manager_households_v1", "deps_resident",
              "crypto", "handover_engine.py", "f2-follow-ups.md", *F2_SECRETS):
        assert p in a, p
    assert "0015-perubahan-legacy-f2.md" in (REPO / "docs/adr/README.md").read_text()


def test_f2_pilot_runbook_names_secrets_without_values():
    t = (REPO / "docs/engineering/runbooks/estate-f2-pilot.md").read_text()
    for env in F2_SECRETS:
        assert env in t, env
    assert 'python -c "import secrets;print(secrets.token_urlsafe(48))"' in t
    assert 'python -c "from cryptography.fernet import Fernet;print(Fernet.generate_key().decode())"' in t
    assert not re.search(r"(APP_TOKEN_SECRET|ESTATE_FIELD_KEY)=[A-Za-z0-9_\-]{16,}", t)


def test_f2_evidence_points_to_existing_tests():
    t = (REPO / "docs/superpowers/plans/2026-12-13-penghuni-f2-bukti.md").read_text()
    refs = re.findall(r"`(backend/tests_[a-z_]+/test_[a-z0-9_]+\.py)::(test_[a-z0-9_]+)`", t)
    assert len({name for _, name in refs}) >= 16
    for path, name in refs:
        src = (REPO / path).read_text()
        assert re.search(rf"^(async )?def {name}\(", src, re.M), (path, name)
