"""G3: legacy hanya menyentuh estate lewat estate.public_api, dari importir tertutup."""

from __future__ import annotations

from pathlib import Path

from scripts.gates.common import (
    GateResult,
    Violation,
    imports,
    is_pkg_file,
    legacy_py,
    module_name,
    parse,
    rel,
    top,
)

GATE = "G3"
ALLOWED_IMPORTERS = {
    "backend/server.py",
    "backend/tenant_data.py",
    "backend/estate_refs.py",
    "backend/handover_engine.py",
}
PUBLIC = "estate.public_api"


def check(root: Path) -> GateResult:
    res = GateResult(GATE)
    for p in legacy_py(root):
        r = rel(root, p)
        for m, line in imports(parse(p), module_name(root, p), is_pkg_file(p)):
            t = top(m)
            if t == "platform_data":
                res.blocking.append(Violation(GATE, r, line, f"legacy dilarang mengimpor {m}"))
            elif t == "estate":
                if not (m == PUBLIC or m.startswith(PUBLIC + ".")):
                    res.blocking.append(
                        Violation(GATE, r, line, f"legacy hanya boleh mengimpor {PUBLIC}, bukan {m}")
                    )
                elif r not in ALLOWED_IMPORTERS:
                    res.blocking.append(
                        Violation(GATE, r, line, f"importir {PUBLIC} tertutup (butuh ADR): {r}")
                    )
    return res
