from conftest import full_card

from scripts.gates import g18_design_card


def test_g18_design_card_requires_seven_headings(tree, fake_specs):
    tree("backend/estate/identity/design_card.md", "## Koleksi `estates`\n### Pemilik\nidentity\n### PII\n\n")
    msgs = [v.message for v in g18_design_card.check(tree.root).blocking]
    assert any("Penulis status" in m for m in msgs) and any("PII" in m and "kosong" in m for m in msgs)


def test_g18_complete_card_passes(tree, fake_specs):
    assert g18_design_card.check(tree.root).blocking == []


def test_g18_missing_section_and_section_bounds(tree, fake_specs):
    card = "backend/estate/identity/design_card.md"
    tree(card, "# Kartu\n\n## Koleksi `lain`\n### Pemilik\nx\n")
    r = g18_design_card.check(tree.root)
    assert [(v.path, v.message) for v in r.blocking] == [(card, "bagian ## Koleksi `estates` tidak ada")]
    # Isi subjudul berhenti di ## berikutnya: teks bagian lain tidak mengisi `Uji wajib` yang kosong.
    tree(card, full_card("estates").replace("isi uji wajib\n", "") + "## Koleksi `lain`\nteks\n")
    r = g18_design_card.check(tree.root)
    assert len(r.blocking) == 1 and "Uji wajib" in r.blocking[0].message and r.blocking[0].line == 14
