"""CSRF legacy (ADR 0016): permintaan tulis dari peramban di situs lain ditolak sebelum auth dan sebelum tulis.

Aturannya sama dengan `estate.api.deps.require_same_origin` (ADR 0014). Kodenya sengaja terpisah: legacy tidak
boleh mengimpor isi estate, dan estate yang rusak tidak boleh mematikan perlindungan ini. Satu tabel uji
(`tests_security/test_csrf_legacy.py`) dijalankan ke kedua penjaga.
"""
import logging
import os
from urllib.parse import urlsplit

from starlette.datastructures import Headers
from starlette.responses import JSONResponse

logger = logging.getLogger("sipro.csrf")

SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
# Dipanggil Meta, Google, TikTok, mitra, dan formulir website developer; tidak memakai cookie sesi.
WEBHOOK_PREFIX = "/api/webhooks/"
# Punya penjaga sendiri dengan format problem+json (= estate.public_api.ROUTE_PREFIXES, dijaga uji).
ESTATE_PREFIXES = ("/api/estate", "/api/resident/v1", "/api/guard/v1", "/api/manager/v1", "/api/partner/v1")
MESSAGE = "Permintaan ditolak karena datang dari situs lain. Buka aplikasi dari alamat resminya, lalu coba lagi."
_NEVER_TRUSTED = frozenset({"", "*", "null"})
_DEV_HOSTS = frozenset({"localhost", "127.0.0.1"})


def _norm(value: str) -> str:
    return value.strip().rstrip("/").lower()


def _origin_of(url: str) -> str:
    try:
        parts = urlsplit(url.strip())
    except ValueError:
        return "null"
    return f"{parts.scheme}://{parts.netloc}".lower() if parts.scheme and parts.netloc else "null"


def _is_dev_origin(origin: str) -> bool:
    """Frontend dev di port lain. Hanya bila COOKIE_SECURE mati (bukan deploy HTTPS)."""
    try:
        parts = urlsplit(origin)
        return parts.scheme == "http" and parts.hostname in _DEV_HOSTS
    except ValueError:
        return False


def foreign_origin(method: str, headers: Headers) -> str | None:
    """Asal asing yang harus ditolak, atau None bila permintaan boleh lewat."""
    if method in SAFE_METHODS:
        return None
    if "origin" in headers:
        origin = _norm(headers["origin"])
    elif "referer" in headers:
        origin = _origin_of(headers["referer"])
    else:  # bukan peramban (curl, antarserver), kecuali Sec-Fetch-Site mengaku dari situs lain
        site = headers.get("sec-fetch-site", "").strip().lower()
        return None if site in ("", "same-origin", "none") else f"sec-fetch-site: {site}"
    if origin in _NEVER_TRUSTED:
        return origin or "(kosong)"
    https_only = os.environ.get("COOKIE_SECURE", "false").lower() == "true"
    host = headers.get("host", "").strip().lower()
    if host and (origin == f"https://{host}" or (not https_only and origin == f"http://{host}")):
        return None
    if origin in {_norm(o) for o in os.environ.get("CORS_ORIGINS", "").split(",")}:
        return None
    if not https_only and _is_dev_origin(origin):
        return None
    return origin


class CsrfGuard:
    """Middleware ASGI murni: respons tidak disangga, jadi streaming (SSE) tetap mengalir."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and not scope["path"].startswith((WEBHOOK_PREFIX, *ESTATE_PREFIXES)):
            asing = foreign_origin(scope["method"], Headers(scope=scope))
            if asing is not None:
                logger.warning("CSRF: %s %.200s ditolak, asal %.200r", scope["method"], scope["path"], asing)
                await JSONResponse({"detail": MESSAGE}, status_code=403)(scope, receive, send)
                return
        await self.app(scope, receive, send)
