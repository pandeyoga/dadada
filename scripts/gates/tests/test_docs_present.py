"""Dokumen aturan (Task 19): AGENTS.md, CLAUDE.md, docs/engineering, ADR 0001–0015, dan runbook."""

import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]

ADR_TITLES = {
    1: "Tenancy", 2: "Replica set", 3: "Ledger kawasan", 4: "Tanggal bisnis", 5: "Uang", 6: "Satu penulis",
    7: "Skema dulu", 8: "Batas estate", 9: "Idempotensi", 10: "Auth aplikasi penghuni", 11: "Demo vs live",
    12: "Alat data legacy", 13: "Estate opsional", 14: "CSRF estate",
    15: "Perubahan legacy F2",
}


def test_adrs_complete():
    files = sorted((REPO / "docs/adr").glob("0*.md"))
    assert len(files) == 15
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
              "runbooks/outbox-failure", "runbooks/dq-findings", "runbooks/personal-data-incident"):
        assert (REPO / f"docs/engineering/{p}.md").stat().st_size > 400, p
    assert "3×24 jam" in (REPO / "docs/engineering/runbooks/personal-data-incident.md").read_text()
    assert "t0_check" in (REPO / "docs/engineering/runbooks/t0-replica-set.md").read_text()
