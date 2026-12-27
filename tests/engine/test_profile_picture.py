from __future__ import annotations

from io import BytesIO
from types import SimpleNamespace

import pytest
from PIL import Image

from stareys._engine.client import WhatsAppClient
from stareys._engine.utils.events import AsyncEventEmitter


class FakeSocket:
    def __init__(self) -> None:
        self.auth = SimpleNamespace(
            creds=SimpleNamespace(me=SimpleNamespace(id="999@s.whatsapp.net", lid="999@lid"))
        )
        self.events = AsyncEventEmitter()
        self.nodes = []

    async def query(self, node, *, timeout_s: float = 60.0):
        self.nodes.append(node)
        return None


def make_png_bytes() -> bytes:
    image = Image.new("RGB", (100, 50), color="red")
    buffer = BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


@pytest.mark.asyncio
async def test_update_profile_picture_converts_to_jpeg() -> None:
    client = object.__new__(WhatsAppClient)
    client.socket = FakeSocket()

    await client.update_profile_picture("123@s.whatsapp.net", make_png_bytes())

    node = client.socket.nodes[0]
    assert node.tag == "iq"
    assert node.attrs["xmlns"] == "w:profile:picture"
    assert node.attrs["type"] == "set"
    picture = node.content[0]
    assert picture.tag == "picture"
    assert picture.attrs == {"type": "image"}
    with Image.open(BytesIO(picture.content)) as result:
        assert result.format == "JPEG"
        assert result.size == (640, 640)

