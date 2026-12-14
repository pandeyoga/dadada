"""Daftar modul spec estate (R10). Hanya literal: dibaca AST oleh gerbang, tanpa impor apa pun."""

SPEC_MODULES: tuple[str, ...] = (
    "estate.identity.models",
    "estate.identity.household_models",
    "estate.communication.models",
    "estate.compliance.models",
)
