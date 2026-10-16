"""Encryption at rest: local key for development, Cloud KMS in production (no network needed here)."""

import os
import stat
from types import SimpleNamespace

import pytest
from cryptography.fernet import Fernet

from app.security import crypto
from app.security.crypto import CryptoError


@pytest.fixture(autouse=True)
def clean(monkeypatch, tmp_path):
    for var in ("SEATALL_KMS_KEY", "SEATALL_LOCAL_ENCRYPTION_KEY", "SEATALL_ENV"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setattr(crypto, "KEY_FILE", tmp_path / "key")
    crypto._local_fernet.cache_clear()
    yield
    crypto._local_fernet.cache_clear()


def test_a_secret_round_trips_and_is_not_readable_at_rest():
    ct, version = crypto.encrypt(b"1//refresh-token")
    assert version == "local-v1" and b"refresh-token" not in ct
    assert crypto.decrypt(ct, version) == b"1//refresh-token"


def test_the_local_key_is_created_once_owner_only_and_reused(tmp_path):
    crypto.encrypt(b"a")
    key_file = tmp_path / "key"
    assert key_file.exists() and stat.S_IMODE(key_file.stat().st_mode) == 0o600
    first = key_file.read_bytes()
    crypto._local_fernet.cache_clear()                      # a new process
    ct, v = crypto.encrypt(b"b")
    assert key_file.read_bytes() == first and crypto.decrypt(ct, v) == b"b"      # same key, still decrypts


def test_tampered_data_or_a_different_key_is_refused(monkeypatch):
    ct, v = crypto.encrypt(b"secret")
    with pytest.raises(CryptoError):
        crypto.decrypt(ct[:-3] + b"xyz", v)
    monkeypatch.setenv("SEATALL_LOCAL_ENCRYPTION_KEY", Fernet.generate_key().decode())
    crypto._local_fernet.cache_clear()
    with pytest.raises(CryptoError):
        crypto.decrypt(ct, v)


def test_production_refuses_the_local_key(monkeypatch):
    monkeypatch.setenv("SEATALL_ENV", "prod")
    with pytest.raises(CryptoError, match="Cloud KMS"):
        crypto.encrypt(b"x")


def test_cloud_kms_is_used_when_configured_and_records_the_key_version(monkeypatch):
    calls = []

    class FakeKms:
        def encrypt(self, request):
            calls.append(("encrypt", request["name"]))
            return SimpleNamespace(ciphertext=b"KMS(" + request["plaintext"] + b")", name=request["name"] + "/cryptoKeyVersions/3")

        def decrypt(self, request):
            calls.append(("decrypt", request["name"]))
            return SimpleNamespace(plaintext=request["ciphertext"][4:-1])

    monkeypatch.setenv("SEATALL_KMS_KEY", "projects/p/locations/us/keyRings/r/cryptoKeys/k")
    monkeypatch.setattr(crypto, "_kms_client", lambda: FakeKms())
    ct, version = crypto.encrypt(b"tok")
    assert version.endswith("/cryptoKeyVersions/3") and ct == b"KMS(tok)"
    assert crypto.decrypt(ct, version) == b"tok"
    assert calls == [("encrypt", "projects/p/locations/us/keyRings/r/cryptoKeys/k"), ("decrypt", "projects/p/locations/us/keyRings/r/cryptoKeys/k")]


def test_a_kms_secret_cannot_be_read_without_kms_and_a_kms_error_is_reported(monkeypatch):
    with pytest.raises(CryptoError, match="SEATALL_KMS_KEY is not set"):
        crypto.decrypt(b"x", "projects/p/.../cryptoKeyVersions/1")
    monkeypatch.setenv("SEATALL_KMS_KEY", "projects/p/locations/us/keyRings/r/cryptoKeys/k")
    monkeypatch.setattr(crypto, "_kms_client", lambda: SimpleNamespace(encrypt=lambda request: (_ for _ in ()).throw(RuntimeError("PERMISSION_DENIED"))))
    with pytest.raises(CryptoError, match="KMS encrypt failed"):
        crypto.encrypt(b"x")
