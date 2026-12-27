from __future__ import annotations

import asyncio
from typing import Any

import pytest

from stareys._engine.socket.socket import WASocket, _child, _children
from stareys._engine.utils.events import AsyncEventEmitter
from stareys._engine.wabinary.types import BinaryNode


def make_socket() -> WASocket:
    sock = object.__new__(WASocket)
    sock.events = AsyncEventEmitter()
    return sock


def node(tag: str, attrs: dict[str, Any] | None = None, content: Any = None) -> BinaryNode:
    return BinaryNode(tag=tag, attrs=attrs or {}, content=content)


@pytest.mark.asyncio
async def test_wgp2_leave_emits_remove() -> None:
    sock = make_socket()
    received: list[dict[str, Any]] = []
    sock.events.on_internal("group-participants.update", lambda v: received.append(v))
    stanza = node(
        "notification",
        {"type": "w:gp2", "from": "1@g.us", "participant": "2@lid"},
        [node("leave", {}, [node("participant", {"jid": "3@lid"})])],
    )
    await sock._on_group_notification(stanza)
    assert received[0]["action"] == "remove"
    assert received[0]["participants"] == [{"id": "3@lid"}]


@pytest.mark.asyncio
async def test_wgp2_created_membership_requests_emits_join_request() -> None:
    sock = make_socket()
    received: list[dict[str, Any]] = []
    sock.events.on_internal("group.join-request", lambda v: received.append(v))
    stanza = node(
        "notification",
        {"type": "w:gp2", "from": "1@g.us", "participant": "2@lid", "participant_pn": "2@s.whatsapp.net"},
        [
            node(
                "created_membership_requests",
                {"request_method": "non_admin_add"},
                [node("requested_user", {"jid": "3@lid", "phone_number": "3@s.whatsapp.net"})],
            )
        ],
    )
    await sock._on_group_notification(stanza)
    assert received[0]["action"] == "created"
    assert received[0]["participant"] == "3@lid"
    assert received[0]["method"] == "non_admin_add"


@pytest.mark.asyncio
async def test_wgp2_revoked_membership_requests_emits_join_request() -> None:
    sock = make_socket()
    received: list[dict[str, Any]] = []
    sock.events.on_internal("group.join-request", lambda v: received.append(v))
    stanza = node(
        "notification",
        {"type": "w:gp2", "from": "1@g.us", "participant": "2@lid"},
        [
            node(
                "revoked_membership_requests",
                {},
                [node("participant", {"jid": "3@lid"})],
            )
        ],
    )
    await sock._on_group_notification(stanza)
    assert received[0]["action"] == "rejected"


@pytest.mark.asyncio
async def test_wgp2_invite_member_add_mode_approval_mode() -> None:
    sock = make_socket()
    received: list[dict[str, Any]] = []
    sock.events.on_internal("groups.update", lambda v: received.extend(v))
    stanza = node(
        "notification",
        {"type": "w:gp2", "from": "1@g.us", "participant": "2@lid"},
        [
            node("invite", {"code": "ABC"}),
            node("member_add_mode", {}, "all_member_add"),
            node("membership_approval_mode", {}, [node("group_join", {"state": "on"})]),
        ],
    )
    await sock._on_group_notification(stanza)
    assert any(item.get("inviteCode") == "ABC" for item in received)
    assert any(item.get("member_add_mode") == "all_member_add" for item in received)
    assert any(item.get("join_approval_mode") is True for item in received)


@pytest.mark.asyncio
async def test_picture_notification_emits_contacts_update() -> None:
    sock = make_socket()
    received: list[Any] = []
    sock.events.on_internal("contacts.update", lambda v: received.extend(v))
    stanza = node(
        "notification",
        {"type": "picture", "from": "1@s.whatsapp.net"},
        [node("set", {"jid": "1@s.whatsapp.net"})],
    )
    await sock._emit_picture_update(stanza)
    assert received[0]["id"] == "1@s.whatsapp.net"
    assert received[0]["imgUrl"] == "changed"
