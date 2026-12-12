"""OTP master portal untuk gerbang verifikasi lama: dibaca dari backend/.env server dev, bukan literal."""
import os
import sys
from pathlib import Path

from dotenv import dotenv_values

ENV_FILE = Path(__file__).resolve().parent.parent / "backend" / ".env"


def master_otp() -> str:
    """Kembalikan PORTAL_MASTER_OTP (env proses lebih dulu, lalu backend/.env); keluar kode 2 bila kosong."""
    val = (os.environ.get("PORTAL_MASTER_OTP") or dotenv_values(ENV_FILE).get("PORTAL_MASTER_OTP") or "").strip()
    if not val:
        print("setel PORTAL_MASTER_OTP di backend/.env server dev (ENV bukan production)", file=sys.stderr)
        sys.exit(2)
    return val
