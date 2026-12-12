"""Daftar modul spec platform (R10). Modul spec estate didaftar di `estate/spec_modules.py` dan
diimpor oleh `estate.public_api`, sehingga platform_data tidak pernah bergantung pada estate (§5.2)."""

from __future__ import annotations

import importlib

from platform_data import schema

# Hanya modul platform_data.*; tidak pernah memuat "estate.*".
SPEC_MODULES: tuple[str, ...] = ("platform_data.specs",)


def load_all() -> tuple[schema.CollectionSpec, ...]:
    """Impor SPEC_MODULES, lalu kembalikan SEMUA spec terdaftar (termasuk estate yang sudah dimuat)."""
    for mod in SPEC_MODULES:
        importlib.import_module(mod)
    return schema.all_specs()
