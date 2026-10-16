"""Encrypting secrets at rest (Google refresh tokens): Cloud KMS in production, a local key in development.

    ciphertext, key_version = encrypt(b"secret")
    plaintext = decrypt(ciphertext, key_version)

Which backend is used is a deployment setting, never a code change:
  - SEATALL_KMS_KEY=projects/.../locations/.../keyRings/.../cryptoKeys/...   -> Cloud KMS. The returned
    key_version is the exact KMS key version that encrypted it (it is stored beside the ciphertext).
  - otherwise a local Fernet key (authenticated encryption, so tampering is detected), read from
    SEATALL_LOCAL_ENCRYPTION_KEY or created on first use in apps/api/.local_encryption_key (git-ignored,
    owner-only). key_version is "local-v1".
  - SEATALL_ENV=prod refuses the local key: production must use KMS.
Nothing here ever logs or returns a key.
"""

import os
import stat
from functools import lru_cache
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken

LOCAL_VERSION = "local-v1"
KEY_FILE = Path(__file__).resolve().parents[2] / ".local_encryption_key"


class CryptoError(Exception):
    """Could not encrypt or decrypt (wrong key, tampered data, or KMS unavailable)."""


def _kms_key() -> str | None:
    return os.getenv("SEATALL_KMS_KEY") or None


def _kms_client():
    from google.cloud import kms      # imported only when KMS is configured (google-cloud-kms)
    return kms.KeyManagementServiceClient()


@lru_cache(maxsize=1)
def _local_fernet() -> Fernet:
    if os.getenv("SEATALL_ENV", "local").lower() in ("prod", "production"):
        raise CryptoError("Production must use Cloud KMS: set SEATALL_KMS_KEY (the local key is for development only)")
    key = os.getenv("SEATALL_LOCAL_ENCRYPTION_KEY")
    if not key:
        if not KEY_FILE.exists():
            fd = os.open(KEY_FILE, os.O_WRONLY | os.O_CREAT | os.O_EXCL, stat.S_IRUSR | stat.S_IWUSR)   # 0600
            with os.fdopen(fd, "wb") as f:
                f.write(Fernet.generate_key())
        key = KEY_FILE.read_text().strip()
    return Fernet(key.encode() if isinstance(key, str) else key)


def encrypt(plaintext: bytes) -> tuple[bytes, str]:
    if _kms_key():
        try:
            resp = _kms_client().encrypt(request={"name": _kms_key(), "plaintext": plaintext})
        except Exception as exc:
            raise CryptoError(f"KMS encrypt failed: {exc}") from exc
        return resp.ciphertext, resp.name                 # resp.name is the key VERSION that was used
    return _local_fernet().encrypt(plaintext), LOCAL_VERSION


def decrypt(ciphertext: bytes, key_version: str) -> bytes:
    if key_version == LOCAL_VERSION:
        try:
            return _local_fernet().decrypt(bytes(ciphertext))
        except InvalidToken as exc:
            raise CryptoError("The stored secret could not be decrypted (wrong key or tampered data)") from exc
    if not _kms_key():
        raise CryptoError(f"This secret was encrypted with {key_version}, but SEATALL_KMS_KEY is not set")
    try:
        # KMS finds the right key version from the ciphertext itself; decrypt against the key, not a version.
        return _kms_client().decrypt(request={"name": _kms_key(), "ciphertext": bytes(ciphertext)}).plaintext
    except Exception as exc:
        raise CryptoError(f"KMS decrypt failed: {exc}") from exc
