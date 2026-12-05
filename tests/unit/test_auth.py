"""Unit tests for scrypt password hashing and verification."""

from __future__ import annotations

from app.auth import constant_time_equal, hash_password, verify_password


def test_scrypt_hash_format_and_roundtrip() -> None:
    hashed = hash_password("MyStrongPass123!")
    parts = hashed.split(":")
    assert len(parts) == 6
    assert parts[:4] == ["scrypt", "16384", "8", "1"]

    assert verify_password("MyStrongPass123!", hashed) is True
    assert verify_password("WrongPass", hashed) is False
    assert verify_password("", hashed) is False


def test_verify_password_rejects_malformed_hashes() -> None:
    assert verify_password("abc", "") is False
    assert verify_password("abc", "pbkdf2:100:1:2:aa:bb") is False
    assert verify_password("abc", "scrypt:bad:8:1:aa:bb") is False
    assert verify_password("abc", "scrypt:16384:8:1:not!base64:bb") is False
    assert constant_time_equal("admin", "admin") is True
    assert constant_time_equal("admin", "other") is False
