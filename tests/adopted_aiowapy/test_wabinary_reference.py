"""WABinary reference-frame tests adapted from aiowapy (MIT).

Source: aiowapy tests/unit/test_wabinary_encode.py and test_wabinary_decode.py.
The reference frames in ``fixtures/wabinary/nodes.json`` come from the aiowapy
test suite. They check the bundled engine against fixed wire bytes instead of
only against its own encoder.
"""

from __future__ import annotations

import base64
import json
import zlib
from pathlib import Path
from typing import Any

import pytest

from stareys._engine.exceptions import DecodeError, EncodeError
from stareys._engine.wabinary import BinaryNode, decode_binary_node, encode_binary_node

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "wabinary" / "nodes.json"


def load_node(payload: dict[str, Any]) -> BinaryNode:
    content = payload.get("content")
    if isinstance(content, list):
        decoded: Any = [load_node(item) for item in content]
    elif isinstance(content, dict) and "$binary" in content:
        decoded = base64.b64decode(content["$binary"])
    else:
        decoded = content
    return BinaryNode(tag=payload["tag"], attrs=dict(payload.get("attrs", {})), content=decoded)


def fixtures() -> list[dict[str, Any]]:
    return json.loads(FIXTURES.read_text(encoding="utf-8"))


@pytest.mark.parametrize("case", fixtures(), ids=lambda case: case["name"])
def test_encode_matches_reference_bytes(case: dict[str, Any]) -> None:
    assert encode_binary_node(load_node(case["node"])).hex() == case["hex"]


@pytest.mark.parametrize("case", fixtures(), ids=lambda case: case["name"])
def test_decode_matches_reference_node(case: dict[str, Any]) -> None:
    decoded = decode_binary_node(bytes.fromhex(case["hex"]))
    assert decoded == load_node(case["decoded"])


def test_encode_empty_attrs_and_no_content() -> None:
    assert encode_binary_node(BinaryNode(tag="presence", attrs={})).hex() == "00f8011f"


def test_encode_rejects_empty_tag() -> None:
    with pytest.raises(EncodeError):
        encode_binary_node(BinaryNode(tag="", attrs={}))


def test_encode_rejects_unknown_content_type() -> None:
    with pytest.raises(EncodeError):
        encode_binary_node(BinaryNode(tag="iq", attrs={}, content=123))  # type: ignore[arg-type]


def test_decode_strips_single_flag_byte() -> None:
    assert decode_binary_node(bytes.fromhex("00f8011f")) == BinaryNode(tag="presence", attrs={})


def test_decoded_binary_is_bytes() -> None:
    decoded = decode_binary_node(bytes.fromhex("00f8061311faff06491234567890030438fc0568656c6c6f"))
    assert decoded.content == b"hello"


def test_decode_rejects_empty_input() -> None:
    with pytest.raises(DecodeError):
        decode_binary_node(b"")


def test_decode_rejects_truncated_frame() -> None:
    with pytest.raises(DecodeError):
        decode_binary_node(bytes.fromhex("00f80819085504291103f801f801"))


def test_roundtrip_with_zlib_compressed_frame() -> None:
    node = BinaryNode(tag="presence", attrs={"type": "available"})
    raw = encode_binary_node(node)
    compressed = b"\x02" + zlib.compress(raw[1:])
    assert decode_binary_node(compressed) == node
