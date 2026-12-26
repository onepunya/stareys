"""XEdDSA signature vector tests adapted from aiowapy (MIT).

Source: aiowapy tests/unit/test_crypto_xeddsa.py and
``fixtures/signal/xeddsa.json``. These vectors come from the Signal reference
implementation and check the bundled engine's Curve25519 signatures against
known signatures.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from stareys._engine.crypto.curve25519_signature import curve25519_sign, curve25519_verify

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "signal" / "xeddsa.json"


def vectors() -> list[dict[str, Any]]:
    return json.loads(FIXTURES.read_text(encoding="utf-8"))


@pytest.mark.parametrize(
    "vector", vectors(), ids=lambda v: f"{v['public'][:8]}-{v['message'][:8] or 'empty'}"
)
def test_verify_reference_signatures(vector: dict[str, Any]) -> None:
    assert curve25519_verify(
        bytes.fromhex(vector["public"]),
        bytes.fromhex(vector["message"]),
        bytes.fromhex(vector["signature"]),
    )


@pytest.mark.parametrize(
    "vector", vectors(), ids=lambda v: f"{v['public'][:8]}-{v['message'][:8] or 'empty'}"
)
def test_own_signature_verifies(vector: dict[str, Any]) -> None:
    signature = curve25519_sign(bytes.fromhex(vector["private"]), bytes.fromhex(vector["message"]))
    assert len(signature) == 64
    assert curve25519_verify(
        bytes.fromhex(vector["public"]), bytes.fromhex(vector["message"]), signature
    )


def test_verify_rejects_tampered_message() -> None:
    vector = vectors()[1]
    assert not curve25519_verify(
        bytes.fromhex(vector["public"]), b"other", bytes.fromhex(vector["signature"])
    )


def test_verify_rejects_tampered_signature() -> None:
    vector = vectors()[1]
    signature = bytearray(bytes.fromhex(vector["signature"]))
    signature[10] ^= 0xFF
    assert not curve25519_verify(
        bytes.fromhex(vector["public"]), bytes.fromhex(vector["message"]), bytes(signature)
    )


def test_verify_rejects_wrong_length_signature() -> None:
    assert not curve25519_verify(bytes(range(32)), b"message", bytes(63))


def test_verify_rejects_wrong_length_key() -> None:
    assert not curve25519_verify(bytes(31), b"message", bytes(64))
