"""G18: tiap spec (design_card != "-") punya bagian ## Koleksi `<nama>` dengan tujuh subjudul berisi (R9).

Berkas kartu yang hilang dilaporkan G5.
"""

from __future__ import annotations

import re
from pathlib import Path

from scripts.gates import common
from scripts.gates.common import GateResult, Violation

GATE = "G18"
HEADINGS = ("Pemilik", "Penulis status", "Invarian", "Indeks", "Retensi", "PII", "Uji wajib")
_H2 = re.compile(r"^#{1,2}\s")
_H3 = re.compile(r"^###\s+(.+?)\s*$")


def section_problems(text: str, name: str) -> list[tuple[int, str]]:
    lines = text.splitlines()
    head = re.compile(rf"^##\s+Koleksi\s+`{re.escape(name)}`\s*$")
    start = next((i for i, ln in enumerate(lines) if head.match(ln)), None)
    if start is None:
        return [(1, f"bagian ## Koleksi `{name}` tidak ada")]
    end = next((i for i in range(start + 1, len(lines)) if _H2.match(lines[i])), len(lines))
    subs: dict[str, tuple[int, list[str]]] = {}
    current: str | None = None
    for i in range(start + 1, end):
        m = _H3.match(lines[i])
        if m:
            current = m.group(1)
            subs.setdefault(current, (i + 1, []))
        elif current is not None:
            subs[current][1].append(lines[i])
    out: list[tuple[int, str]] = []
    for h in HEADINGS:
        if h not in subs:
            out.append((start + 1, f"Koleksi `{name}`: subjudul `### {h}` tidak ada"))
        elif not "".join(subs[h][1]).strip():
            out.append((subs[h][0], f"Koleksi `{name}`: isi `### {h}` kosong"))
    return out


def check(root: Path) -> GateResult:
    res = GateResult(GATE)
    specs, errs = common.gate_specs(root, GATE)
    res.blocking += errs
    for s in specs:
        card = s.design_card
        p = Path(root) / card
        if card == "-" or not p.is_file():
            continue
        for line, msg in section_problems(p.read_text(encoding="utf-8"), s.name):
            res.blocking.append(Violation(GATE, card, line, msg))
    return res
