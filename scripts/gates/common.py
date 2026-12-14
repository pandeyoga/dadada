"""Kerangka bersama gerbang statis AST."""

from __future__ import annotations

import ast
import importlib
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class Violation:
    gate: str
    path: str
    line: int
    message: str


@dataclass
class GateResult:
    gate: str
    blocking: list[Violation] = field(default_factory=list)  # mode B
    ratchet: dict[str, int] = field(default_factory=dict)  # mode R: path legacy -> jumlah


NEW_PY_DIRS = ("backend/platform_data", "backend/estate")
THIRD_PARTY_ESTATE = frozenset({"fastapi", "starlette", "pydantic", "pydantic_core", "apscheduler"})
THIRD_PARTY_PLATFORM = THIRD_PARTY_ESTATE | {"pymongo", "bson", "motor", "cryptography"}
STDLIB = frozenset(sys.stdlib_module_names)


def rel(root: Path, p: Path) -> str:
    return Path(p).resolve().relative_to(Path(root).resolve()).as_posix()


def py_files(root: Path, rel_dir: str) -> list[Path]:
    base = Path(root) / rel_dir
    if not base.is_dir():
        return []
    return sorted(p for p in base.rglob("*.py") if "__pycache__" not in p.parts)


def new_py(root: Path) -> list[Path]:
    out: list[Path] = []
    for d in NEW_PY_DIRS:
        out.extend(py_files(root, d))
    return out


def legacy_py(root: Path) -> list[Path]:
    out: list[Path] = []
    for p in py_files(root, "backend"):
        r = rel(root, p)
        if any(r.startswith(d + "/") for d in NEW_PY_DIRS):
            continue
        if r.split("/")[1].startswith("tests") and len(r.split("/")) > 2:
            continue
        out.append(p)
    return out


def module_name(root: Path, p: Path) -> str:
    """backend/estate/api/x.py -> "estate.api.x" (paket: nama paketnya)."""
    parts = Path(rel(root, p)).with_suffix("").parts
    if parts[0] == "backend":
        parts = parts[1:]
    if parts and parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join(parts)


# Berkas yang gagal di-parse: (path, baris). Dikosongkan dan dibaca oleh run.py.
PARSE_ERRORS: list[tuple[Path, int]] = []


def parse(p: Path) -> ast.Module:
    """Parse berkas; bila gagal, catat di PARSE_ERRORS dan kembalikan modul kosong."""
    try:
        return ast.parse(Path(p).read_text(encoding="utf-8"), filename=str(p))
    except (SyntaxError, UnicodeDecodeError, ValueError) as e:
        PARSE_ERRORS.append((Path(p), getattr(e, "lineno", None) or 1))
        return ast.Module(body=[], type_ignores=[])


def imports(tree: ast.Module, module: str, is_pkg: bool = False) -> list[tuple[str, int]]:
    """Semua impor (termasuk di dalam fungsi / TYPE_CHECKING): (nama modul absolut, baris).

    `from X import a` menghasilkan "X.a" (a bisa submodul); `from X import *` menghasilkan "X".
    Impor relatif di-resolve dari `module`.
    """
    pkg_parts = module.split(".") if module else []
    if not is_pkg and pkg_parts:
        pkg_parts = pkg_parts[:-1]
    out: list[tuple[str, int]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            out.extend((a.name, node.lineno) for a in node.names)
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                keep = len(pkg_parts) - (node.level - 1)
                base = pkg_parts[: max(keep, 0)]
                if node.module:
                    base = base + node.module.split(".")
                mod = ".".join(base)
            else:
                mod = node.module or ""
            for a in node.names:
                if a.name == "*" or not mod:
                    out.append((mod or a.name, node.lineno))
                else:
                    out.append((f"{mod}.{a.name}", node.lineno))
    return sorted(out, key=lambda t: t[1])


def top(name: str) -> str:
    return name.split(".")[0]


def is_pkg_file(p: Path) -> bool:
    return Path(p).name == "__init__.py"


def import_aliases(tree: ast.Module) -> dict[str, str]:
    """Nama lokal -> nama dotted asal, dari semua impor (`import os as o` -> o:os)."""
    out: dict[str, str] = {}
    for n in ast.walk(tree):
        if isinstance(n, ast.Import):
            for a in n.names:
                out[a.asname or a.name.split(".")[0]] = a.name if a.asname else a.name.split(".")[0]
        elif isinstance(n, ast.ImportFrom) and not n.level and n.module:
            for a in n.names:
                out[a.asname or a.name] = f"{n.module}.{a.name}"
    return out


def resolve_dotted(e: ast.expr, aliases: dict[str, str]) -> str | None:
    """Ekspresi Name/Attribute -> nama dotted dengan alias dipulihkan; None bila bukan rantai nama."""
    parts: list[str] = []
    while isinstance(e, ast.Attribute):
        parts.append(e.attr)
        e = e.value
    if not isinstance(e, ast.Name):
        return None
    parts.append(aliases.get(e.id, e.id))
    return ".".join(reversed(parts))


def module_str_consts(tree: ast.Module) -> dict[str, str]:
    out: dict[str, str] = {}
    for n in tree.body:
        if isinstance(n, ast.Assign) and isinstance(n.value, ast.Constant) and isinstance(n.value.value, str):
            out.update({t.id: n.value.value for t in n.targets if isinstance(t, ast.Name)})
    return out


# --- seam spec koleksi (G4, G5, G11, G18) ------------------------------------------------------

REGISTRY_FILE = "backend/platform_data/registry.py"
ESTATE_SPEC_MODULES_FILE = "backend/estate/spec_modules.py"


def _literal_spec_modules(p: Path) -> set[str]:
    """String literal di `SPEC_MODULES = (...)` / `SPEC_MODULES: ... = (...)` tingkat modul."""
    out: set[str] = set()
    if not p.is_file():
        return out
    for n in parse(p).body:
        if isinstance(n, ast.Assign):
            targets, value = n.targets, n.value
        elif isinstance(n, ast.AnnAssign) and n.value is not None:
            targets, value = [n.target], n.value
        else:
            continue
        if any(isinstance(t, ast.Name) and t.id == "SPEC_MODULES" for t in targets):
            out |= {
                e.value for e in ast.walk(value) if isinstance(e, ast.Constant) and isinstance(e.value, str)
            }
    return out


def spec_modules(root: Path) -> frozenset[str]:
    """Gabungan literal SPEC_MODULES di registry platform dan estate/spec_modules.py (dibaca AST)."""
    root = Path(root)
    return frozenset(
        _literal_spec_modules(root / REGISTRY_FILE) | _literal_spec_modules(root / ESTATE_SPEC_MODULES_FILE)
    )


def load_specs(root: Path) -> tuple[Any, ...]:
    """Satu-satunya jalan gerbang ke registry spec (tes mengganti fungsi ini lewat monkeypatch).

    Tanpa registry di pohon -> (). Modul spec estate diimpor langsung (bukan estate.public_api).
    """
    backend = Path(root).resolve() / "backend"
    if not (backend / "platform_data" / "registry.py").is_file():
        return ()
    loaded = sys.modules.get("platform_data")
    loaded_from = getattr(loaded, "__file__", None)
    if loaded_from and not Path(loaded_from).resolve().is_relative_to(backend):
        raise RuntimeError(f"platform_data sudah dimuat dari akar lain: {loaded_from}")
    if str(backend) not in sys.path:
        sys.path.append(str(backend))
    if (backend / "estate" / "spec_modules.py").is_file():
        for mod in importlib.import_module("estate.spec_modules").SPEC_MODULES:
            importlib.import_module(mod)
    return tuple(importlib.import_module("platform_data.registry").load_all())


def gate_specs(root: Path, gate: str) -> tuple[tuple[Any, ...], list[Violation]]:
    """Spec lewat `load_specs`; registry yang gagal dimuat menjadi pelanggaran blocking, bukan crash."""
    try:
        return tuple(load_specs(root)), []
    except Exception as e:
        return (), [Violation(gate, REGISTRY_FILE, 1, f"registry spec gagal dimuat: {type(e).__name__}: {e}")]
