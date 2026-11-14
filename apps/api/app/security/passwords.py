"""Password hashes for sign-in: argon2id with the library's defaults. Only the hash is ever stored (users.password_hash)."""

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

_hasher = PasswordHasher()
MAX_LENGTH = 200          # longer input is refused before hashing, so a huge "password" cannot be used to burn CPU


def hash_password(password: str) -> str:
    if not password or len(password) > MAX_LENGTH:
        raise ValueError("a password must be 1 to %d characters" % MAX_LENGTH)
    return _hasher.hash(password)


def verify_password(password: str, stored: str | None) -> bool:
    """True when `password` matches `stored`. A missing or malformed hash is simply False."""
    if not password or len(password) > MAX_LENGTH or not stored:
        return False
    try:
        return _hasher.verify(stored, password)
    except (VerificationError, InvalidHashError):
        return False


def needs_rehash(stored: str) -> bool:
    return _hasher.check_needs_rehash(stored)


# A real hash of a random value: checking a login for an unknown email still costs one verification, so timing does not give away who has an account.
DUMMY_HASH = _hasher.hash("not-a-password-anyone-has")
