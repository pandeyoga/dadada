"""Env rahasia/integrasi harus kosong walau backend/.env ada (db.py memanggil load_dotenv)."""

import os


def test_sanitized_env_is_blank_after_db_import():
    import db  # noqa: F401

    keys = {"ENV", "DEMO_MODE", "PORTAL_MASTER_OTP", "ANTHROPIC_API_KEY", "EMERGENT_LLM_KEY"}
    keys |= {"WHATSAPP_TOKEN", "WHATSAPP_PHONE_ID", "WHATSAPP_VERIFY_TOKEN"}
    keys |= {k for k in os.environ if k.startswith("WHATSAPP_")}
    assert all(os.environ.get(k) == "" for k in keys), [k for k in keys if os.environ.get(k) != ""]
