"""Crypto vector tests adapted from aiowapy (MIT).

Source: aiowapy tests/unit/test_crypto_primitives.py. The test values are
public standards vectors (RFC 5869, RFC 4231, RFC 7748, NIST AES) and
roundtrip checks. Function names and call shapes follow the bundled engine.
"""

from __future__ import annotations

import hashlib
import hmac

import pytest
from cryptography.exceptions import InvalidTag

from stareys._engine.crypto.aes import (
    aes_decrypt_cbc_pkcs7,
    aes_decrypt_gcm,
    aes_encrypt_cbc_pkcs7,
    aes_encrypt_gcm,
)
from stareys._engine.crypto.curve import DefaultCurve25519Provider
from stareys._engine.crypto.hkdf import hkdf_sha256, hmac_sha256, sha256


def test_hkdf_rfc5869_case_1() -> None:
    okm = hkdf_sha256(
        ikm=bytes.fromhex("0b" * 22),
        length=42,
        salt=bytes.fromhex("000102030405060708090a0b0c"),
        info=bytes.fromhex("f0f1f2f3f4f5f6f7f8f9"),
    )
    assert okm.hex() == (
        "3cb25f25faacd57a90434f64d0362f2a2d2d0a90cf1a5a4c5db02d56ecc4c5bf34007208d5b887185865"
    )


def test_hkdf_rfc5869_case_2_long_inputs() -> None:
    okm = hkdf_sha256(
        ikm=bytes(range(0x00, 0x50)),
        length=82,
        salt=bytes(range(0x60, 0xB0)),
        info=bytes(range(0xB0, 0x100)),
    )
    assert okm.hex() == (
        "b11e398dc80327a1c8e7f78c596a49344f012eda2d4efad8a050cc4c19afa97c"
        "59045a99cac7827271cb41c65e590e09da3275600c2f09b8367793a9aca3db71"
        "cc30c58179ec3e87c14c01d5c1f3434f1d87"
    )


def test_hkdf_rfc5869_case_3_empty_salt_and_info() -> None:
    okm = hkdf_sha256(ikm=bytes.fromhex("0b" * 22), length=42, salt=b"", info=b"")
    assert okm.hex() == (
        "8da4e775a563c18f715f802a063c5a31b8a11f5c5ee1879ec3454e5f3c738d2d9d201395faa4b61a96c8"
    )


def test_hmac_sha256_rfc4231_case_2() -> None:
    assert hmac_sha256(b"Jefe", b"what do ya want for nothing?").hex() == (
        "5bdcc146bf60754e6a042426089575c75a003f089d2739839dec58b964ec3843"
    )
    assert hmac.new(b"Jefe", b"what do ya want for nothing?", hashlib.sha256).digest() == hmac_sha256(
        b"Jefe", b"what do ya want for nothing?"
    )


def test_sha256() -> None:
    assert sha256(b"abc").hex() == (
        "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
    )


def test_aes_gcm_roundtrip_with_aad() -> None:
    key = bytes(range(32))
    iv = bytes(range(12))
    encrypted = aes_encrypt_gcm(b"secret", key=key, iv=iv, aad=b"header")
    assert aes_decrypt_gcm(encrypted, key=key, iv=iv, aad=b"header") == b"secret"


def test_aes_gcm_rejects_wrong_aad() -> None:
    key = bytes(range(32))
    iv = bytes(range(12))
    encrypted = aes_encrypt_gcm(b"secret", key=key, iv=iv, aad=b"header")
    with pytest.raises(InvalidTag):
        aes_decrypt_gcm(encrypted, key=key, iv=iv, aad=b"other")


def test_aes_gcm_rejects_tampered_ciphertext() -> None:
    key = bytes(range(32))
    iv = bytes(range(12))
    encrypted = bytearray(aes_encrypt_gcm(b"secret", key=key, iv=iv, aad=b""))
    encrypted[0] ^= 0xFF
    with pytest.raises(InvalidTag):
        aes_decrypt_gcm(bytes(encrypted), key=key, iv=iv, aad=b"")


def test_aes_cbc_roundtrip_with_padding() -> None:
    key = bytes(range(32))
    iv = bytes(range(16))
    for size in (0, 1, 15, 16, 17, 4096):
        plaintext = bytes(size)
        encrypted = aes_encrypt_cbc_pkcs7(plaintext, key=key, iv=iv)
        assert len(encrypted) % 16 == 0
        assert aes_decrypt_cbc_pkcs7(encrypted, key=key, iv=iv) == plaintext


def test_aes_cbc_rejects_bad_padding() -> None:
    key = bytes(range(32))
    iv = bytes(range(16))
    ciphertext = aes_encrypt_cbc_pkcs7(b"data", key=key, iv=iv)
    tampered = ciphertext[:-1] + bytes([ciphertext[-1] ^ 0xFF])
    with pytest.raises(ValueError):
        aes_decrypt_cbc_pkcs7(tampered, key=key, iv=iv)


def test_x25519_rfc7748_vector() -> None:
    alice_private = bytes.fromhex("77076d0a7318a57d3c16c17251b26645df4c2f87ebc0992ab177fba51db92c2a")
    bob_public = bytes.fromhex("de9edb7d7b7dc1b4d35b61c2ece435373f8343c85b78674dadfc7e146f882b4f")
    shared = "4a5d9d5ba4ce2de1728e3bf480350f25e07e21c947d19e3376f09b3c1e161742"
    provider = DefaultCurve25519Provider()
    assert provider.shared_key(alice_private, bob_public).hex() == shared


def test_generate_keypair_is_usable_for_shared_key() -> None:
    provider = DefaultCurve25519Provider()
    alice = provider.generate_keypair()
    bob = provider.generate_keypair()
    assert len(alice.private) == 32 and len(alice.public) == 32
    assert provider.shared_key(alice.private, bob.public) == provider.shared_key(
        bob.private, alice.public
    )
