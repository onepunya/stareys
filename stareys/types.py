"""Python data types for Stareys events.

Each type wraps the JSON-safe upstream Baileys payload. Known fields are
available as typed attributes; the original decoded payload is kept in
``.raw`` so no upstream field is lost during conversion. Missing upstream
fields become ``None`` (or ``False`` for ``from_me``), so optional fields are
predictable.

Generic events (events without a dedicated class) are delivered as
``Event(event=..., payload=..., raw=...)``.
"""

from __future__ import annotations

import copy
import json
from dataclasses import dataclass, field
from typing import Any, Mapping

from .events import Events


def _as_dict(value: Any) -> dict[str, Any]:
    return dict(value) if isinstance(value, Mapping) else {}


def _as_list(value: Any) -> list[Any]:
    return list(value) if isinstance(value, (list, tuple)) else []


def _as_str(value: Any) -> str | None:
    return value if isinstance(value, str) else None


def _as_int(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value)
    if isinstance(value, str):
        try:
            return int(value)
        except ValueError:
            return None
    return None


def _as_bool(value: Any) -> bool | None:
    return value if isinstance(value, bool) else None


def _copy_raw(raw: Any) -> Any:
    try:
        return copy.deepcopy(raw)
    except Exception:
        return raw


_MEDIA_KINDS = (
    "imageMessage",
    "videoMessage",
    "audioMessage",
    "documentMessage",
    "stickerMessage",
)

_TEXT_FIELDS = (
    "text",
    "caption",
    "selectedDisplayText",
    "selectedButtonId",
    "selectedRowId",
    "title",
)


def _interactive_text(interactive: Mapping[str, Any]) -> str | None:
    """Pick the response id (or body text) from an interactive button reply."""
    native = interactive.get("nativeFlowResponseMessage")
    if isinstance(native, Mapping):
        params_json = native.get("paramsJson") or native.get("paramsJSON") or native.get("params_json")
        if isinstance(params_json, str):
            try:
                params = json.loads(params_json)
            except ValueError:
                params = None
            if isinstance(params, Mapping):
                for name in ("id", "selectedId", "selected_id", "rowId", "row_id"):
                    value = params.get(name)
                    if isinstance(value, str) and value:
                        return value
    for name in _TEXT_FIELDS:
        value = interactive.get(name)
        if isinstance(value, str) and value:
            return value
    body = interactive.get("body")
    if isinstance(body, Mapping):
        text = body.get("text")
        if isinstance(text, str) and text.strip():
            return text.strip()
    return None


def _extract_text(content: Mapping[str, Any]) -> str | None:
    conversation = content.get("conversation")
    if isinstance(conversation, str):
        return conversation
    # A button or list tap reports the chosen id, not the label shown on it.
    for kind, field_name in (
        ("templateButtonReplyMessage", "selectedId"),
        ("buttonsResponseMessage", "selectedButtonId"),
    ):
        inner = content.get(kind)
        if isinstance(inner, Mapping):
            value = inner.get(field_name)
            if isinstance(value, str) and value:
                return value
    listed = content.get("listResponseMessage")
    if isinstance(listed, Mapping):
        reply = listed.get("singleSelectReply")
        if isinstance(reply, Mapping):
            value = reply.get("selectedRowId")
            if isinstance(value, str) and value:
                return value
    for kind in (
        "extendedTextMessage",
        "imageMessage",
        "videoMessage",
        "documentMessage",
        "buttonsResponseMessage",
        "listResponseMessage",
        "templateButtonReplyMessage",
        "reactionMessage",
    ):
        inner = content.get(kind)
        if not isinstance(inner, Mapping):
            continue
        for name in _TEXT_FIELDS:
            value = inner.get(name)
            if isinstance(value, str) and value:
                return value
    interactive = content.get("interactiveResponseMessage")
    if isinstance(interactive, Mapping):
        return _interactive_text(interactive)
    return None


@dataclass(frozen=True, kw_only=True)
class MessageKey:
    """Key that identifies a WhatsApp message."""

    remote_jid: str | None = None
    from_me: bool = False
    id: str | None = None
    participant: str | None = None
    raw: Mapping[str, Any] = field(default_factory=dict, repr=False, compare=False)

    @classmethod
    def from_raw(cls, raw: Any) -> "MessageKey":
        data = _as_dict(raw)
        return cls(
            remote_jid=_as_str(data.get("remoteJid")),
            from_me=bool(data.get("fromMe", False)),
            id=_as_str(data.get("id")),
            participant=_as_str(data.get("participant")),
            raw=data,
        )

    def to_dict(self) -> dict[str, Any]:
        return _copy_raw(dict(self.raw))


@dataclass(frozen=True, kw_only=True)
class MediaMetadata:
    """Best-effort metadata for a media message."""

    kind: str
    mimetype: str | None = None
    file_length: int | None = None
    width: int | None = None
    height: int | None = None
    seconds: int | None = None
    caption: str | None = None
    raw: Mapping[str, Any] = field(default_factory=dict, repr=False, compare=False)

    @classmethod
    def from_content(cls, content: Any) -> "MediaMetadata | None":
        data = _as_dict(content)
        for kind in _MEDIA_KINDS:
            inner = data.get(kind)
            if isinstance(inner, Mapping):
                return cls(
                    kind=kind,
                    mimetype=_as_str(inner.get("mimetype")),
                    file_length=_as_int(inner.get("fileLength")),
                    width=_as_int(inner.get("width")),
                    height=_as_int(inner.get("height")),
                    seconds=_as_int(inner.get("seconds")),
                    caption=_as_str(inner.get("caption")),
                    raw=dict(inner),
                )
        return None

    def to_dict(self) -> dict[str, Any]:
        return _copy_raw(dict(self.raw))


@dataclass(frozen=True, kw_only=True)
class Message:
    """One WhatsApp message: an item in a ``MessageEvent`` or a sent message."""

    key: MessageKey
    text: str | None = None
    timestamp: int | None = None
    push_name: str | None = None
    status: int | None = None
    media: MediaMetadata | None = None
    message: Mapping[str, Any] = field(default_factory=dict, repr=False)
    raw: Mapping[str, Any] = field(default_factory=dict, repr=False, compare=False)

    @classmethod
    def from_raw(cls, raw: Any) -> "Message":
        data = _as_dict(raw)
        content = _as_dict(data.get("message"))
        return cls(
            key=MessageKey.from_raw(data.get("key")),
            text=_extract_text(content),
            timestamp=_as_int(data.get("messageTimestamp")),
            push_name=_as_str(data.get("pushName")),
            status=_as_int(data.get("status")),
            media=MediaMetadata.from_content(content),
            message=content,
            raw=data,
        )

    def to_dict(self) -> dict[str, Any]:
        return _copy_raw(dict(self.raw))


@dataclass(frozen=True, kw_only=True)
class MessageEvent:
    """Payload of ``Events.MESSAGE`` (upstream ``messages.upsert``).

    An upsert can carry one or many messages. ``messages`` keeps all of them.
    ``text`` and ``key`` are shortcuts for the first message.
    """

    event: str = Events.MESSAGE
    messages: tuple[Message, ...] = ()
    upsert_type: str | None = None
    request_id: str | None = None
    raw: Mapping[str, Any] = field(default_factory=dict, repr=False, compare=False)

    @property
    def text(self) -> str | None:
        return self.messages[0].text if self.messages else None

    @property
    def key(self) -> MessageKey | None:
        return self.messages[0].key if self.messages else None

    def to_dict(self) -> dict[str, Any]:
        return _copy_raw(dict(self.raw))


def message_event_from_raw(payload: Any) -> MessageEvent:
    data = _as_dict(payload)
    messages = tuple(Message.from_raw(item) for item in _as_list(data.get("messages")))
    return MessageEvent(
        messages=messages,
        upsert_type=_as_str(data.get("type")),
        request_id=_as_str(data.get("requestId")),
        raw=data,
    )


@dataclass(frozen=True, kw_only=True)
class ConnectionUpdate:
    """Payload of ``connection_update``, ``connected`` and ``disconnected``.

    ``qr`` is authentication material: Stareys never logs it.
    """

    event: str = Events.CONNECTION_UPDATE
    connection: str | None = None
    is_new_login: bool | None = None
    qr: str | None = None
    received_pending_notifications: bool | None = None
    is_online: bool | None = None
    last_disconnect: Mapping[str, Any] | None = None
    raw: Mapping[str, Any] = field(default_factory=dict, repr=False, compare=False)

    @classmethod
    def from_raw(cls, raw: Any, event: str = Events.CONNECTION_UPDATE) -> "ConnectionUpdate":
        data = _as_dict(raw)
        last = data.get("lastDisconnect")
        return cls(
            event=event,
            connection=_as_str(data.get("connection")),
            is_new_login=_as_bool(data.get("isNewLogin")),
            qr=_as_str(data.get("qr")),
            received_pending_notifications=_as_bool(data.get("receivedPendingNotifications")),
            is_online=_as_bool(data.get("isOnline")),
            last_disconnect=dict(last) if isinstance(last, Mapping) else None,
            raw=data,
        )

    def to_dict(self) -> dict[str, Any]:
        return _copy_raw(dict(self.raw))


@dataclass(frozen=True, kw_only=True)
class QrCodeUpdate:
    """Payload of ``qr_code``: one QR string to show to the user.

    ``qr`` is authentication material: Stareys never logs it.
    """

    event: str = Events.QR_CODE
    qr: str = field(default="", repr=False)
    raw: Mapping[str, Any] = field(default_factory=dict, repr=False, compare=False)

    @classmethod
    def from_raw(cls, raw: Any) -> "QrCodeUpdate":
        data = _as_dict(raw)
        return cls(qr=_as_str(data.get("qr")) or "", raw=data)

    def to_dict(self) -> dict[str, Any]:
        return _copy_raw(dict(self.raw))


@dataclass(frozen=True, kw_only=True)
class PairingCodeUpdate:
    """Payload of ``pairing_code``: an 8-character code to enter on the phone.

    ``code`` is authentication material: Stareys never logs it.
    """

    event: str = Events.PAIRING_CODE
    code: str = field(default="", repr=False)
    phone_number: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {"event": self.event, "code": self.code, "phone_number": self.phone_number}


@dataclass(frozen=True, kw_only=True)
class CredentialsUpdate:
    """Payload of ``creds_update``.

    Credentials contain authentication keys. The typed event exposes only the
    names of the changed top-level fields. Secret values stay out of ordinary
    event payloads; explicit raw access is available through
    ``client.on_raw("creds.update")``.
    """

    event: str = Events.CREDS_UPDATE
    changed_fields: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {"event": self.event, "changed_fields": list(self.changed_fields)}

    @classmethod
    def from_raw(cls, raw: Any) -> "CredentialsUpdate":
        return cls(changed_fields=tuple(sorted(_as_dict(raw).keys())))


@dataclass(frozen=True, kw_only=True)
class Chat:
    """A chat entry from ``chats.upsert`` / ``chats.update``."""

    id: str | None = None
    name: str | None = None
    unread_count: int | None = None
    archived: bool | None = None
    raw: Mapping[str, Any] = field(default_factory=dict, repr=False, compare=False)

    @classmethod
    def from_raw(cls, raw: Any) -> "Chat":
        data = _as_dict(raw)
        return cls(
            id=_as_str(data.get("id")),
            name=_as_str(data.get("name")),
            unread_count=_as_int(data.get("unreadCount")),
            archived=_as_bool(data.get("archived")),
            raw=data,
        )

    def to_dict(self) -> dict[str, Any]:
        return _copy_raw(dict(self.raw))


@dataclass(frozen=True, kw_only=True)
class Contact:
    """A contact entry from ``contacts.upsert`` / ``contacts.update``."""

    id: str | None = None
    name: str | None = None
    notify: str | None = None
    lid: str | None = None
    phone_number: str | None = None
    username: str | None = None
    raw: Mapping[str, Any] = field(default_factory=dict, repr=False, compare=False)

    @classmethod
    def from_raw(cls, raw: Any) -> "Contact":
        data = _as_dict(raw)
        return cls(
            id=_as_str(data.get("id")),
            name=_as_str(data.get("name")),
            notify=_as_str(data.get("notify")),
            lid=_as_str(data.get("lid")),
            phone_number=_as_str(data.get("phoneNumber")),
            username=_as_str(data.get("username")),
            raw=data,
        )

    def to_dict(self) -> dict[str, Any]:
        return _copy_raw(dict(self.raw))


@dataclass(frozen=True, kw_only=True)
class Participant:
    """A group participant."""

    id: str | None = None
    role: str | None = None
    raw: Mapping[str, Any] = field(default_factory=dict, repr=False, compare=False)

    @classmethod
    def from_raw(cls, raw: Any) -> "Participant":
        data = _as_dict(raw)
        role = _as_str(data.get("admin"))
        if role is None:
            if data.get("isSuperAdmin") is True:
                role = "superadmin"
            elif data.get("isAdmin") is True:
                role = "admin"
        return cls(id=_as_str(data.get("id")), role=role, raw=data)

    def to_dict(self) -> dict[str, Any]:
        return _copy_raw(dict(self.raw))


@dataclass(frozen=True, kw_only=True)
class Group:
    """A group entry from ``groups.upsert`` / ``groups.update``."""

    id: str | None = None
    subject: str | None = None
    owner: str | None = None
    participants: tuple[Participant, ...] = ()
    raw: Mapping[str, Any] = field(default_factory=dict, repr=False, compare=False)

    @classmethod
    def from_raw(cls, raw: Any) -> "Group":
        data = _as_dict(raw)
        subject = _as_str(data.get("subject")) or _as_str(data.get("notify"))
        return cls(
            id=_as_str(data.get("id")),
            subject=subject,
            owner=_as_str(data.get("owner")),
            participants=tuple(Participant.from_raw(item) for item in _as_list(data.get("participants"))),
            raw=data,
        )

    def to_dict(self) -> dict[str, Any]:
        return _copy_raw(dict(self.raw))


@dataclass(frozen=True, kw_only=True)
class Receipt:
    """One receipt update from ``message-receipt.update``."""

    key: MessageKey = field(default_factory=MessageKey, repr=False)
    user_jid: str | None = None
    receipt_timestamp: int | None = None
    read_timestamp: int | None = None
    played_timestamp: int | None = None
    raw: Mapping[str, Any] = field(default_factory=dict, repr=False, compare=False)

    @classmethod
    def from_raw(cls, raw: Any) -> "Receipt":
        data = _as_dict(raw)
        receipt = _as_dict(data.get("receipt"))
        return cls(
            key=MessageKey.from_raw(data.get("key")),
            user_jid=_as_str(receipt.get("userJid")),
            receipt_timestamp=_as_int(receipt.get("receiptTimestamp")),
            read_timestamp=_as_int(receipt.get("readTimestamp")),
            played_timestamp=_as_int(receipt.get("playedTimestamp")),
            raw=data,
        )

    def to_dict(self) -> dict[str, Any]:
        return _copy_raw(dict(self.raw))


@dataclass(frozen=True, kw_only=True)
class PresenceUpdate:
    """Payload of ``presence_update``."""

    event: str = Events.PRESENCE_UPDATE
    chat_id: str | None = None
    presences: Mapping[str, Any] = field(default_factory=dict)
    raw: Mapping[str, Any] = field(default_factory=dict, repr=False, compare=False)

    @classmethod
    def from_raw(cls, raw: Any) -> "PresenceUpdate":
        data = _as_dict(raw)
        presences = data.get("presences")
        return cls(
            chat_id=_as_str(data.get("id")),
            presences=dict(presences) if isinstance(presences, Mapping) else {},
            raw=data,
        )

    def to_dict(self) -> dict[str, Any]:
        return _copy_raw(dict(self.raw))


@dataclass(frozen=True, kw_only=True)
class Event:
    """Generic event for a Stareys event without a dedicated Python class."""

    event: str
    payload: Any = None
    raw: Any = None

    def to_dict(self) -> dict[str, Any]:
        return {"event": self.event, "payload": _copy_raw(self.payload)}


_LIST_TYPES = {
    Events.CHATS_UPSERT: Chat,
    Events.CHATS_UPDATE: Chat,
    Events.CONTACTS_UPSERT: Contact,
    Events.CONTACTS_UPDATE: Contact,
    Events.GROUPS_UPSERT: Group,
    Events.GROUPS_UPDATE: Group,
}


def convert_event(event: str, payload: Any) -> Any:
    """Convert an upstream payload to the Python value for a Stareys event.

    The conversion never modifies the upstream payload; every typed object
    keeps it in ``.raw``. Unknown event ids fall back to :class:`Event`.
    """
    if event == Events.MESSAGE:
        return message_event_from_raw(payload)
    if event in (Events.CONNECTION_UPDATE, Events.CONNECTED, Events.DISCONNECTED):
        return ConnectionUpdate.from_raw(payload, event)
    if event == Events.QR_CODE:
        return QrCodeUpdate.from_raw(payload)
    if event == Events.CREDS_UPDATE:
        return CredentialsUpdate.from_raw(payload)
    item_type = _LIST_TYPES.get(event)
    if item_type is not None:
        return tuple(item_type.from_raw(item) for item in _as_list(payload))
    if event == Events.MESSAGE_RECEIPT_UPDATE:
        return tuple(Receipt.from_raw(item) for item in _as_list(payload))
    if event == Events.PRESENCE_UPDATE:
        return PresenceUpdate.from_raw(payload)
    return Event(event=event, payload=payload, raw=payload)


__all__ = [
    "Event",
    "MessageKey",
    "MediaMetadata",
    "Message",
    "MessageEvent",
    "ConnectionUpdate",
    "QrCodeUpdate",
    "PairingCodeUpdate",
    "CredentialsUpdate",
    "Chat",
    "Contact",
    "Participant",
    "Group",
    "Receipt",
    "PresenceUpdate",
    "convert_event",
    "message_event_from_raw",
]
