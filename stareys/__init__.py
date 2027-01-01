"""Stareys: a Python-first async WhatsApp library.

Stareys is a Python-first WhatsApp library. The engine is PyLeys, a pure
Python implementation of the WhatsApp Web Multi-Device protocol, bundled as
``stareys._engine``. Everything runs in one Python process and one asyncio
loop: no Node.js, no native addon, and no HTTP server.

The public API offers ``Client``, ``Events``, ``client.on``, ``client.on_raw``,
``start`` / ``stop`` / ``run``, QR and pairing-code login, session persistence,
text and media sending, and the generic ``send()`` for engine message content
such as buttons, lists, polls and reactions. Stareys is not affiliated with
WhatsApp or Meta.
"""

from .client import Client
from .engine import RawEvent
from .events import Events
from .exceptions import (
    BridgeCallError,
    ClientStateError,
    RuntimeStartError,
    RuntimeUnavailableError,
    StareysError,
)
from .types import (
    Chat,
    ConnectionUpdate,
    Contact,
    CredentialsUpdate,
    PairingCodeUpdate,
    QrCodeUpdate,
    Event,
    Group,
    MediaMetadata,
    Message,
    MessageEvent,
    MessageKey,
    Participant,
    PresenceUpdate,
    Receipt,
)

__version__ = "0.1.3"

# Engine configuration types are loaded on first use to keep import light.
_ENGINE_EXPORTS = (
    "SocketConfig",
    "Devices",
    "Browsers",
    "BrowserIdentity",
    "DeviceIdentity",
)


def __getattr__(name: str) -> object:
    if name in _ENGINE_EXPORTS:
        from . import _engine

        return getattr(_engine, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(_ENGINE_EXPORTS))


__all__ = [
    "__version__",
    "Client",
    "Events",
    "RawEvent",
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
    "StareysError",
    "RuntimeUnavailableError",
    "RuntimeStartError",
    "ClientStateError",
    "BridgeCallError",
    *_ENGINE_EXPORTS,
]
