"""Daftar modul handler outbox estate. Hanya literal: `public_api` mengimpornya (galat dicatat)."""

HANDLER_MODULES: tuple[str, ...] = (
    "estate.identity.household_service",
    "estate.identity.auth_service",
    "estate.communication.service",
)
