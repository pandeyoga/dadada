import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

CARD_HEADINGS = ("Pemilik", "Penulis status", "Invarian", "Indeks", "Retensi", "PII", "Uji wajib")


class Tree:
    def __init__(self, root: Path):
        self.root = root

    def __call__(self, relpath: str, text: str) -> Path:
        p = self.root / relpath
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
        return p


@pytest.fixture
def tree(tmp_path):
    return Tree(tmp_path)


def fake_spec(**over) -> SimpleNamespace:
    """Spec palsu berbentuk CollectionSpec (atribut saja; gerbang tidak mengimpor platform_data)."""
    base = dict(
        name="estates",
        owner="estate.identity.service",
        status_field="status",
        transitions={"active": frozenset({"archived"})},
        indexes=(
            SimpleNamespace(
                name="uq_estates_code",
                keys=(("org_id", 1), ("code", 1)),
                unique=True,
                business_key=True,
                global_scope=False,
                ttl_seconds=None,
                partial=None,
            ),
        ),
        design_card="backend/estate/identity/design_card.md",
        model=None,
        money=False,
        base_fields=True,
    )
    base.update(over)
    return SimpleNamespace(**base)


def full_card(name: str) -> str:
    return f"## Koleksi `{name}`\n" + "".join(f"### {h}\nisi {h.lower()}\n" for h in CARD_HEADINGS)


@pytest.fixture
def fake_specs(tree, monkeypatch):
    from scripts.gates import common

    specs = (fake_spec(),)
    monkeypatch.setattr(common, "load_specs", lambda root: specs)
    tree(specs[0].design_card, "# Kartu desain identity\n\n" + full_card("estates"))
    return specs
