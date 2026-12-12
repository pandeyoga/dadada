"""G2: batas impor estate dan platform_data."""

from __future__ import annotations

from pathlib import Path

from scripts.gates.common import (
    STDLIB,
    THIRD_PARTY_ESTATE,
    THIRD_PARTY_PLATFORM,
    GateResult,
    Violation,
    imports,
    is_pkg_file,
    module_name,
    parse,
    py_files,
    rel,
    top,
)

GATE = "G2"
DB_ALLOWED = "backend/platform_data/collections.py"


def check(root: Path) -> GateResult:
    res = GateResult(GATE)
    for p in py_files(root, "backend/estate"):
        r = rel(root, p)
        if r.startswith("backend/estate/adapters/"):
            continue  # urusan G19
        ok = STDLIB | THIRD_PARTY_ESTATE | {"platform_data", "estate"}
        for m, line in imports(parse(p), module_name(root, p), is_pkg_file(p)):
            if top(m) not in ok:
                res.blocking.append(Violation(GATE, r, line, f"estate tidak boleh mengimpor {m}"))
    for p in py_files(root, "backend/platform_data"):
        r = rel(root, p)
        ok = STDLIB | THIRD_PARTY_PLATFORM | {"platform_data"}
        for m, line in imports(parse(p), module_name(root, p), is_pkg_file(p)):
            if top(m) == "db" and r == DB_ALLOWED:
                continue
            if top(m) not in ok:
                res.blocking.append(Violation(GATE, r, line, f"platform_data tidak boleh mengimpor {m}"))
    return res
