from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, create_autospec

import pytest

from stareys._engine.socket import WASocket
from stareys.client import Client


@pytest.mark.asyncio
async def test_client_group_wrappers_delegate() -> None:
    client = object.__new__(Client)
    socket = create_autospec(WASocket, instance=True)
    socket.group_metadata = AsyncMock(return_value={"id": "1@g.us"})
    socket.profile_picture_url = AsyncMock(return_value="https://example.com/pic.jpg")
    engine = SimpleNamespace(socket=socket)
    engine.group_metadata = AsyncMock(side_effect=AssertionError("should use socket"))
    for name in (
        "leave_group",
        "update_group_subject",
        "update_group_description",
        "update_group_setting",
        "update_group_participants",
        "profile_picture_url",
    ):
        setattr(engine, name, AsyncMock(return_value="https://example.com/pic.jpg" if name == "profile_picture_url" else None))
    client._engine = engine

    await client.group_metadata("1@g.us")
    await client.leave_group("1@g.us")
    await client.update_group_subject("1@g.us", "New")
    await client.update_group_description("1@g.us", "Desc")
    await client.update_group_setting("1@g.us", "locked")
    await client.update_group_participants("1@g.us", ["2@s.whatsapp.net"], "add")
    url = await client.profile_picture_url("1@g.us", picture_type="image")

    assert url == "https://example.com/pic.jpg"
    socket.group_metadata.assert_awaited_once_with("1@g.us")
    engine.profile_picture_url.assert_awaited_once_with(
        "1@g.us", picture_type="image", timeout_s=20.0, update_store=True
    )
