"""Meta-uji: setiap probe R3 yang dibalik (ruling R2) punya uji pembalik bernama test_<id>_*."""
import re
from pathlib import Path

IDS = ["t01", "t02", "t05", "t05b", "t06", "t07", "t08", "t09", "t10", "t11", "t12a", "t12b", "t12c", "t12d",
       "t13", "t14", "t15", "t23", "t24", "t26", "t27", "t28"]


def test_every_r3_probe_has_inverted_test():
    src = "\n".join(p.read_text() for p in Path(__file__).parent.glob("test_*.py")
                    if p.name != Path(__file__).name)
    assert [i for i in IDS if not re.search(rf"def test_{i}_", src)] == []

