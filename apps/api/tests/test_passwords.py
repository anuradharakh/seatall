"""Password hashes: argon2id, never the password itself."""

import pytest

from app.security.passwords import DUMMY_HASH, MAX_LENGTH, hash_password, needs_rehash, verify_password


def test_a_hash_is_not_the_password_and_checks_only_that_password():
    stored = hash_password("correct horse battery")
    assert stored.startswith("$argon2id$") and "correct horse" not in stored
    assert verify_password("correct horse battery", stored)
    assert not verify_password("correct horse batterY", stored)


def test_the_same_password_gets_a_different_hash_each_time():
    assert hash_password("same-password-1") != hash_password("same-password-1")


def test_nothing_stored_or_a_broken_hash_never_matches():
    assert not verify_password("anything", None) and not verify_password("anything", "")
    assert not verify_password("anything", "not-a-hash")
    assert not verify_password("", hash_password("x-password-1"))


def test_an_over_long_password_is_refused_before_it_is_hashed():
    with pytest.raises(ValueError):
        hash_password("a" * (MAX_LENGTH + 1))
    with pytest.raises(ValueError):
        hash_password("")
    assert not verify_password("a" * (MAX_LENGTH + 1), hash_password("fine-password-1"))


def test_the_dummy_hash_is_a_real_hash_that_nobody_can_match():
    assert DUMMY_HASH.startswith("$argon2id$") and not verify_password("", DUMMY_HASH) and not needs_rehash(DUMMY_HASH)
