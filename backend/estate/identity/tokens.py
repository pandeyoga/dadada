"""Token warga: akses JWT `resident_app` (HS256) dan refresh opak per perangkat (R9).

JWT ditulis dengan `hmac`/`hashlib` stdlib (G2: estate tidak mengimpor PyJWT), format RFC 7519 sehingga
pustaka JWT standar bisa membacanya. Dekode ketat (T10-c): segmen header wajib sama persis dengan header
kanonik yang kami cetak (tidak ada parse JSON header), HMAC diperiksa atas segmen mentah sebelum JSON apa pun
diurai, tanda tangan dibandingkan sebagai segmen base64url kanonik secara waktu-konstan (menutup kelenturan
bit sisa base64), `type` wajib `resident_app`, `exp` wajib.
Kunci dari env `APP_TOKEN_SECRET` (>= 32 karakter, tanpa nilai bawaan; R4), dibaca tiap panggilan.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
import os
import re
import secrets
from dataclasses import dataclass
from datetime import datetime

from platform_data import errors
from platform_data.bizdate import now_utc

ENV = "APP_TOKEN_SECRET"
SECRET_MIN_LEN = 32
ACCESS_TTL_SECONDS = 900
ACCESS_TYPE = "resident_app"
_MAX_LEN = 4096
_B64URL = re.compile(r"[A-Za-z0-9_-]*")
_HEADER = {"alg": "HS256", "typ": "JWT"}
_REFRESH_DID = re.compile(r"[A-Za-z0-9_-]{1,64}")
_REFRESH_RAND = re.compile(r"[A-Za-z0-9_-]{43,86}")
_REFRESH_BYTES = 32


@dataclass(frozen=True)
class AccessClaims:
    sub: str
    org_id: str
    did: str
    exp: int


def _key() -> bytes:
    raw = os.environ.get(ENV) or ""
    if len(raw) < SECRET_MIN_LEN:
        raise errors.ConfigMissing(ENV)
    return raw.encode("utf-8")


def ensure_configured() -> None:
    """ConfigMissing (503) bila kunci tidak sah; dipanggil sebelum efek apa pun (mis. kode terpakai)."""
    _key()


def _b64e(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64d(seg: str) -> bytes:
    if not _B64URL.fullmatch(seg):
        raise ValueError("bukan base64url")
    return base64.urlsafe_b64decode(seg + "=" * (-len(seg) % 4))


def _json_seg(obj: dict) -> str:
    return _b64e(json.dumps(obj, separators=(",", ":"), sort_keys=True).encode("utf-8"))


def _sign(key: bytes, signing_input: str) -> bytes:
    return hmac.new(key, signing_input.encode("ascii"), hashlib.sha256).digest()


_HEADER_SEG = _json_seg(_HEADER)  # `{"alg":"HS256","typ":"JWT"}`, byte-identik dengan PyJWT


def mint_access(*, org_id: str, portal_user_id: str, device_doc_id: str, now: datetime) -> str:
    key = _key()
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("now wajib aware")
    iat = int(now.timestamp())
    claims = {
        "sub": portal_user_id,
        "org_id": org_id,
        "did": device_doc_id,
        "type": ACCESS_TYPE,
        "iat": iat,
        "exp": iat + ACCESS_TTL_SECONDS,
    }
    signing_input = f"{_HEADER_SEG}.{_json_seg(claims)}"
    return f"{signing_input}.{_b64e(_sign(key, signing_input))}"


def _nonempty(v: object) -> bool:
    return isinstance(v, str) and 0 < len(v) <= 128


def decode_access(token: str, *, now: datetime | None = None) -> AccessClaims:
    """Klaim token akses sah; selain itu `Unauthenticated` (kunci tidak sah: `ConfigMissing`)."""
    key = _key()
    if not isinstance(token, str) or not token or len(token) > _MAX_LEN:
        raise errors.Unauthenticated()
    parts = token.split(".")
    if len(parts) != 3:
        raise errors.Unauthenticated()
    head_seg, body_seg, sig_seg = parts
    # Segmen ASCII base64url saja (syarat `compare_digest` untuk str), header dipatok tanpa parse JSON.
    if not all(_B64URL.fullmatch(seg) for seg in parts) or not hmac.compare_digest(head_seg, _HEADER_SEG):
        raise errors.Unauthenticated()
    expected = _b64e(_sign(key, f"{head_seg}.{body_seg}"))
    if not hmac.compare_digest(sig_seg, expected):
        raise errors.Unauthenticated()
    try:  # hanya masukan bertanda tangan sah yang sampai ke sini
        claims = json.loads(_b64d(body_seg))
    except (ValueError, binascii.Error, UnicodeError, RecursionError):
        raise errors.Unauthenticated() from None
    if not isinstance(claims, dict) or claims.get("type") != ACCESS_TYPE:
        raise errors.Unauthenticated()
    exp = claims.get("exp")
    if isinstance(exp, bool) or not isinstance(exp, int):
        raise errors.Unauthenticated()
    current = int((now or now_utc()).timestamp())
    if current >= exp:
        raise errors.Unauthenticated()
    sub, org_id, did = claims.get("sub"), claims.get("org_id"), claims.get("did")
    if not (_nonempty(sub) and _nonempty(org_id) and _nonempty(did)):
        raise errors.Unauthenticated()
    return AccessClaims(sub=sub, org_id=org_id, did=did, exp=exp)


# --- refresh opak (R9) ---------------------------------------------------------------------------


def refresh_hash(token: str) -> str:
    """sha256 hex token utuh: satu-satunya bentuk yang disimpan (`app_devices.refresh_hash`)."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def new_refresh(device_doc_id: str) -> tuple[str, str]:
    """(`<device_doc_id>.<rahasia urlsafe 32 byte>`, sha256 hex)."""
    if not _REFRESH_DID.fullmatch(device_doc_id or ""):
        raise ValueError("device_doc_id tidak sah untuk token refresh")
    token = f"{device_doc_id}.{secrets.token_urlsafe(_REFRESH_BYTES)}"
    return token, refresh_hash(token)


def split_refresh(token: str | None) -> tuple[str, str] | None:
    """(device_doc_id, rahasia) bila bentuknya sah, selain itu None."""
    if not isinstance(token, str) or len(token) > 200:
        return None
    did, sep, rand = token.partition(".")
    if not sep or not _REFRESH_DID.fullmatch(did) or not _REFRESH_RAND.fullmatch(rand):
        return None
    return did, rand
