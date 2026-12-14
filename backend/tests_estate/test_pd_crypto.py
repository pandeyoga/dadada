"""Enkripsi field Fernet dan masking."""

import pytest
from cryptography.fernet import Fernet
from platform_data import crypto, errors


def test_roundtrip_and_nondeterministic():
    a, b = crypto.encrypt("rahasia"), crypto.encrypt("rahasia")
    assert a != b and crypto.decrypt(a) == crypto.decrypt(b) == "rahasia"


def test_missing_or_bad_key_raises_config_missing(monkeypatch):
    token = crypto.encrypt("x")
    for bad in ("", "bukan-kunci"):
        monkeypatch.setenv("ESTATE_FIELD_KEY", bad)
        assert crypto.key_configured() is False
        with pytest.raises(errors.ConfigMissing):
            crypto.encrypt("x")
        with pytest.raises(errors.ConfigMissing):
            crypto.decrypt(token)
    monkeypatch.setenv("ESTATE_FIELD_KEY", Fernet.generate_key().decode())
    assert crypto.key_configured() is True
    with pytest.raises(errors.ConfigMissing):  # token dari kunci lain
        crypto.decrypt(token)


def test_masks():
    assert crypto.mask_phone("+6281234567890") == "+62812****7890"
    assert crypto.mask_tail("1234567890") == "•••• 7890"
