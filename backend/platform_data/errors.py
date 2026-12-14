"""Galat platform: status HTTP, kode problem+json, dan pesan bawaan (Bahasa Indonesia)."""

from __future__ import annotations

from typing import Any, ClassVar


class PDError(Exception):
    status: ClassVar[int] = 500
    code: ClassVar[str] = "internal_error"
    message: ClassVar[str] = "Terjadi kesalahan internal."
    headers: ClassVar[dict[str, str]] = {}

    def __init__(
        self, message: str | None = None, *, context: dict[str, Any] | None = None, **extra: Any
    ) -> None:
        self.detail: str = message if message is not None else type(self).message
        # `extra` dikirim ke klien (status < 500); `context` internal: hanya log/debug.
        self.extra: dict[str, Any] = extra
        self.context: dict[str, Any] = dict(context or {})
        super().__init__(self.detail)


class NotFound(PDError):
    status, code, message = 404, "not_found", "Data tidak ditemukan."


class Forbidden(PDError):
    status, code, message = 403, "forbidden", "Akses ditolak."


class StateConflict(PDError):
    status, code, message = 409, "state_conflict", "Data sudah berubah. Muat ulang lalu coba lagi."


class IllegalTransition(PDError):
    status, code, message = 409, "illegal_transition", "Perubahan status ini tidak diizinkan."


class Duplicate(PDError):
    status, code, message = 409, "duplicate", "Data dengan kunci yang sama sudah ada."


class CrossOriginRejected(PDError):
    status, code, message = 403, "cross_origin_rejected", "Permintaan dari situs lain ditolak."


class IdempotencyKeyRequired(PDError):
    status, code, message = (
        428,
        "idempotency_key_required",
        "Header Idempotency-Key wajib untuk permintaan ini.",
    )


class RequestInProgress(PDError):
    status, code, message = (
        409,
        "request_in_progress",
        "Permintaan yang sama sedang diproses. Tunggu sebentar.",
    )


class IdempotencyKeyReused(PDError):
    status, code, message = (
        422,
        "idempotency_key_reused",
        "Idempotency-Key ini sudah dipakai untuk permintaan lain.",
    )


class ReplicaSetRequired(PDError):
    status, code = 503, "replica_set_required"
    message = "Fitur kawasan belum tersedia di server ini (database belum replica set)."


class EstateNotReady(PDError):
    status, code, message = 503, "estate_not_ready", "Fitur kawasan sedang tidak siap. Hubungi admin."


class EstateDisabled(PDError):
    status, code, message = 503, "estate_disabled", "Fitur kawasan belum dinyalakan untuk instance ini."


class RateLimited(PDError):
    status, code, message = 429, "rate_limited", "Terlalu banyak permintaan. Coba lagi nanti."


class ScopeError(PDError):
    status, code, message = 500, "scope_error", "Terjadi kesalahan internal."


class TxRequired(PDError):
    status, code, message = 500, "tx_required", "Terjadi kesalahan internal."


class UnknownCollection(PDError):
    status, code, message = 500, "unknown_collection", "Terjadi kesalahan internal."


class FailpointError(PDError):
    status, code, message = 500, "failpoint", "Terjadi kesalahan internal."


class Unauthenticated(PDError):
    status, code, message = 401, "unauthenticated", "Sesi berakhir. Silakan masuk lagi."
    headers: ClassVar[dict[str, str]] = {"WWW-Authenticate": "Bearer"}


class InvalidCode(PDError):
    status, code, message = 400, "invalid_code", "Kode salah atau sudah tidak berlaku."


class StepUpRequired(PDError):
    status, code, message = 403, "step_up_required", "Verifikasi ulang diperlukan."


class InvalidRequest(PDError):
    status, code, message = 422, "invalid_request", "Permintaan tidak valid."


class LimitReached(PDError):
    status, code, message = 409, "limit_reached", "Batas jumlah tercapai."


class ConfigMissing(PDError):
    status, code, message = 503, "config_missing", "Layanan belum dikonfigurasi."


class ScopeConflict(InvalidRequest):
    code, message = "scope_conflict", "Cakupan bertabrakan dengan cakupan aktif lain."
