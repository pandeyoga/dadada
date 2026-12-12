"""G15: karantina prototipe. Hitungan useProto( per berkas = ratchet; live/ tak boleh pakai store/demo."""

from __future__ import annotations

import re
from pathlib import Path

from scripts.gates.common import GateResult, Violation, rel

GATE = "G15"
PROTO = "frontend/src/prototype"
LIVE = PROTO + "/services/live/"
STORE_FILE = PROTO + "/services/useStore.js"
BAD_BASENAMES = {"store", "useStore", "fixtures", "demo"}
IMPORT_RE = re.compile(
    r"""import\s[^;'"]*?\bfrom\s*['"]([^'"]+)['"]|import\s*['"]([^'"]+)['"]|require\(\s*['"]([^'"]+)['"]\s*\)""",
    re.S,
)


def _js(root: Path, sub: str) -> list[Path]:
    base = Path(root) / sub
    return sorted(base.rglob("*.js")) if base.is_dir() else []


def _bad_spec(spec: str) -> bool:
    parts = [s for s in spec.split("/") if s not in ("", ".", "..")]
    if not parts:
        return False
    return (
        Path(parts[-1]).stem in BAD_BASENAMES
        or "services/demo" in spec
        or parts[0] == "demo"
        or "/demo/" in spec
    )


def check(root: Path) -> GateResult:
    res = GateResult(GATE)
    for p in _js(root, PROTO):
        r = rel(root, p)
        if r == STORE_FILE or "/__tests__/" in r or r.startswith(LIVE):
            continue
        n = len(re.findall(r"\buseProto\(", p.read_text(encoding="utf-8", errors="replace")))
        if n:
            res.ratchet[r] = n
    for p in _js(root, LIVE.rstrip("/")):
        r = rel(root, p)
        if "/__tests__/" in r:
            continue
        text = p.read_text(encoding="utf-8", errors="replace")
        for m in re.finditer(r"\buseProto\(", text):
            res.blocking.append(
                Violation(
                    GATE, r, text.count("\n", 0, m.start()) + 1, "services/live dilarang memakai useProto"
                )
            )
        for m in IMPORT_RE.finditer(text):
            spec = next(g for g in m.groups() if g)
            if _bad_spec(spec):
                line = text.count("\n", 0, m.start(1) if m.group(1) else m.start()) + 1
                res.blocking.append(Violation(GATE, r, line, f"services/live dilarang mengimpor {spec}"))
    return res
