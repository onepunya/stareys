"""Convert engine payloads to JSON-safe, Baileys-shaped dictionaries.

The bundled PyLeys engine emits Python objects (dataclasses, protobuf
messages, exceptions). Stareys handlers work on JSON-safe dictionaries that
keep Baileys field names, so typed events such as ``MessageEvent`` and
``ConnectionUpdate`` stay the same as before. Secrets in credentials are
never included in credentials update payloads.
"""

from __future__ import annotations

import base64
import dataclasses
import json
from typing import Any, Mapping

_CRED_SAFE_FIELDS = ("me", "account", "platform", "registered", "pairing_code")


def _proto_to_dict(message: Any) -> dict[str, Any]:
    from google.protobuf.json_format import MessageToDict

    return MessageToDict(message, preserving_proto_field_name=False)


def _is_proto_message(value: Any) -> bool:
    return hasattr(value, "DESCRIPTOR") and hasattr(value, "SerializeToString")


def _message_key(value: Any) -> dict[str, Any]:
    return {
        "remoteJid": getattr(value, "remote_jid", None),
        "fromMe": bool(getattr(value, "from_me", False)),
        "id": getattr(value, "id", None),
        "participant": getattr(value, "participant", None),
    }


def _wa_message(value: Any) -> dict[str, Any]:
    data: dict[str, Any] = {
        "key": _message_key(value.key),
        "message": _proto_to_dict(value.message),
        "messageTimestamp": value.message_timestamp,
    }
    if value.push_name is not None:
        data["pushName"] = value.push_name
    quoted = getattr(value, "quoted_message", None)
    if quoted is not None:
        data["quotedMessage"] = {
            "key": _message_key(quoted.key),
            "message": _proto_to_dict(quoted.message) if quoted.message is not None else {},
            "text": quoted.text,
        }
    return data


def _connection(value: Any) -> dict[str, Any]:
    last = getattr(value, "last_disconnect", None)
    return {
        "connection": getattr(value, "connection", None),
        "qr": getattr(value, "qr", None),
        "isNewLogin": getattr(value, "is_new_login", None),
        "lastDisconnect": {"message": str(last)} if last is not None else None,
    }


def _creds(value: Any) -> dict[str, Any]:
    """Summary of a credential update without any secret material."""
    if isinstance(value, Mapping):
        return {name: to_jsonable(value[name]) for name in _CRED_SAFE_FIELDS if name in value}
    data: dict[str, Any] = {}
    for name in _CRED_SAFE_FIELDS:
        item = getattr(value, name, None)
        if name == "me" and item is not None:
            data["me"] = {
                "id": getattr(item, "id", None),
                "lid": getattr(item, "lid", None),
                "name": getattr(item, "name", None),
            }
        elif name == "account" and item is not None:
            data["account"] = to_jsonable(item)
        elif item is not None and not isinstance(item, bool):
            data[name] = item
        elif name == "registered":
            data[name] = bool(item)
    return data


def to_jsonable(value: Any) -> Any:
    """Return a JSON-safe copy of an engine value."""
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, (bytes, bytearray, memoryview)):
        return {"__type": "Buffer", "data": base64.b64encode(bytes(value)).decode("ascii")}
    if _is_proto_message(value):
        return _proto_to_dict(value)
    if isinstance(value, BaseException):
        return {"name": type(value).__name__, "message": str(value)}
    if isinstance(value, Mapping):
        return {str(key): to_jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set, frozenset)):
        return [to_jsonable(item) for item in value]
    if isinstance(value, (bytes, bytearray)):
        return to_jsonable(bytes(value))
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        # Engine message and connection objects map to Baileys field names.
        if hasattr(value, "message_timestamp") and hasattr(value, "key"):
            return _wa_message(value)
        if hasattr(value, "messages") and hasattr(value, "type"):
            return {
                "messages": [to_jsonable(item) for item in value.messages],
                "type": value.type,
                "requestId": getattr(value, "request_id", None),
            }
        if hasattr(value, "remote_jid") and hasattr(value, "from_me"):
            return _message_key(value)
        if hasattr(value, "connection") and hasattr(value, "last_disconnect"):
            return _connection(value)
        if hasattr(value, "noise_key") and hasattr(value, "registered"):
            return _creds(value)
        return {
            field.name: to_jsonable(getattr(value, field.name)) for field in dataclasses.fields(value)
        }
    if hasattr(value, "value") and isinstance(getattr(value, "value"), (str, int)):
        return value.value  # enum
    return str(value)


def upstream_payload(name: str, value: Any) -> Any:
    """Convert one emitted engine event payload to its Stareys raw form."""
    if name == "creds.update":
        return _creds(value)
    return to_jsonable(value)


def raw_text(name: str, data: Any) -> str | None:
    """Serialize converted payload to the JSON text exposed on ``RawEvent.raw``."""
    try:
        return json.dumps(data, ensure_ascii=False)
    except (TypeError, ValueError):
        return None


__all__ = ["to_jsonable", "upstream_payload", "raw_text"]
