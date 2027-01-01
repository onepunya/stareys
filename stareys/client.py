"""Public Stareys client: async handlers over the bundled Python engine.

The engine is PyLeys, a pure-Python WhatsApp Web Multi-Device client. It runs
in the same process and the same asyncio loop as the Stareys client: no Node.js,
no native addon, no HTTP server.

The public API covers typed handlers through ``@client.on(Events.X)``, raw
upstream handlers through ``@client.on_raw(...)``, the ``start()`` / ``stop()``
/ ``run()`` lifecycle, QR and pairing-code login, session persistence, and
message sending through ``send_message()`` / ``reply()``, ``send_image()`` /
``send_video()`` / ``send_audio()`` / ``send_document()`` / ``send_sticker()``,
web-view helpers ``send_buttons()`` and ``send_rich_html()``, message actions
``react()`` / ``edit_message()`` / ``delete_message()`` / ``mark_read()`` /
``download_media()``, presence helpers ``send_typing()`` / ``send_recording()``,
call helper ``reject_call()``, and the generic ``send()`` for any engine message
content (lists, polls, carousels, and more).
"""

from __future__ import annotations

import asyncio
import contextlib
import inspect
import json
import logging
import mimetypes
import os
import platform
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any, Awaitable, Callable, Mapping, TypeVar

from .convert import raw_text, upstream_payload
from .engine import RawEvent
from .events import ALL_EVENTS, DERIVED_EVENTS, Events, events_for_upstream
from .exceptions import BridgeCallError, ClientStateError, RuntimeStartError
from .logging import get_logger
from .types import Event, Message, MessageEvent, MessageKey, PairingCodeUpdate, QrCodeUpdate, convert_event

if TYPE_CHECKING:
    from ._engine import SocketConfig, WhatsAppClient

Handler = Callable[[Any], Awaitable[Any] | Any]
T = TypeVar("T", bound=Handler)
MediaSource = str | os.PathLike[str] | bytes | bytearray | memoryview
_MEDIA_KINDS = ("image", "video", "audio", "document", "sticker")
_LOG_LEVELS = ("fatal", "error", "warn", "info", "debug", "trace", "silent")
# Engine events that have no Stareys typed mapping but stay reachable with on_raw().
_EXTRA_UPSTREAM = ("stanza.call",)


class Client:
    """Stareys WhatsApp client backed by the bundled PyLeys engine.

    Example::

        from stareys import Client, Events

        client = Client("session")

        @client.on(Events.MESSAGE)
        async def on_message(event):
            print(event.text)

        client.run()

    ``session`` is the directory where the engine keeps the authentication
    state. ``client.on`` handlers run on the asyncio event loop, in
    registration order. Register raw upstream handlers with
    ``@client.on_raw("messages.upsert")`` (exact upstream event name) or
    ``@client.on_raw()`` (every subscribed upstream event).
    """

    def __init__(
        self,
        session: str | os.PathLike[str] = "session",
        *,
        auto_connect: bool = True,
        reconnect: bool = True,
        log_level: str = "silent",
        event_queue_size: int = 1024,
        logger: logging.Logger | None = None,
        config: "SocketConfig | None" = None,
        store_path: str | os.PathLike[str] | None = None,
    ) -> None:
        if isinstance(session, os.PathLike):
            session_path = Path(session)
        elif isinstance(session, str):
            if not session.strip():
                raise ValueError("session path must not be empty")
            session_path = Path(session)
        else:
            raise TypeError("session must be a string or path-like object")
        for name, value in (("auto_connect", auto_connect), ("reconnect", reconnect)):
            if not isinstance(value, bool):
                raise TypeError(f"{name} must be a bool")
        if not isinstance(log_level, str):
            raise TypeError("log_level must be a string")
        if log_level not in _LOG_LEVELS:
            raise ValueError(f"log_level must be one of: {', '.join(_LOG_LEVELS)}")
        if isinstance(event_queue_size, bool) or not isinstance(event_queue_size, int):
            raise TypeError("event_queue_size must be an int")
        if event_queue_size < 1:
            raise ValueError("event_queue_size must be at least 1")
        if store_path is not None and not isinstance(store_path, (str, os.PathLike)):
            raise TypeError("store_path must be a string, path-like object or None")
        self.session = session_path
        self._store_path = Path(store_path) if store_path is not None else None
        self._config = config
        self._auto_connect = auto_connect
        self._reconnect = reconnect
        self._log_level = log_level
        self._event_queue_size = event_queue_size
        self._logger = logger or get_logger("client")
        self._starting = False
        self._handlers: dict[str, list[Handler]] = {}
        self._raw_handlers: dict[str | None, list[Handler]] = {}
        self._engine: "WhatsAppClient | None" = None
        self._auth_state: Any = None
        self._connect_task: asyncio.Task[None] | None = None
        self._dispatcher_task: asyncio.Task[None] | None = None
        self._queue: asyncio.Queue[RawEvent | None] | None = None
        self._stopped: asyncio.Event | None = None
        self._info: dict[str, Any] = {}
        self._connected = False
        self._dropped = 0
        self._unmapped_seen: set[str] = set()
        self._unmapped_events: dict[str, int] = {}

    # ------------------------------------------------------------------ handlers
    def on(self, event: str) -> Callable[[T], T]:
        """Decorator: register a handler for a Stareys event identifier.

        Raises ``ValueError`` for an unknown event identifier. The handler
        receives the converted event object. Async handlers are awaited; a
        plain function is also accepted and called directly.
        """
        if event not in ALL_EVENTS and event != Events.UNKNOWN:
            raise ValueError(f"unknown Stareys event: {event!r}")
        return self._register(self._handlers, event)

    def on_raw(self, name: str | None = None) -> Callable[[T], T]:
        """Decorator: register a handler for upstream engine events.

        ``name`` is the exact upstream event name, for example
        ``"messages.upsert"``. Omit it (``@client.on_raw()``) to receive every
        subscribed upstream event. The handler receives a :class:`RawEvent`
        with the upstream name, the JSON-safe payload and its JSON text.
        """
        if name is not None and not isinstance(name, str):
            raise TypeError("raw event name must be a string or None")
        return self._register(self._raw_handlers, name)

    def _register(self, table: dict[Any, list[Handler]], key: Any) -> Callable[[T], T]:
        def decorator(func: T) -> T:
            table.setdefault(key, []).append(func)
            return func

        return decorator

    # ------------------------------------------------------------------ state
    @property
    def is_running(self) -> bool:
        """True while the client is started (engine and dispatcher active)."""
        return self._engine is not None

    @property
    def is_connected(self) -> bool:
        """True after a ``connection.update`` with ``open`` and before ``close``."""
        return self._connected

    @property
    def engine(self) -> "WhatsAppClient | None":
        """The underlying PyLeys client, or None before start()."""
        return self._engine

    @property
    def info(self) -> dict[str, Any]:
        """Runtime information (engine name and versions). Empty before start."""
        return dict(self._info)

    @property
    def dropped_events(self) -> int:
        """Number of events dropped because the internal event queue was full."""
        return self._dropped

    @property
    def unmapped_events(self) -> dict[str, int]:
        """Counts of upstream event names received without a Stareys mapping."""
        return dict(self._unmapped_events)

    # ------------------------------------------------------------------ lifecycle
    async def start(self) -> "Client":
        """Open the session, create the engine client and start dispatching."""
        if self._engine is not None or self._starting:
            raise ClientStateError("client is already running")
        self._starting = True
        engine = None
        try:
            from ._engine import WhatsAppClient, __version__ as engine_version
            from ._engine import SocketConfig

            config = self._config
            if config is None:
                config = SocketConfig(auto_reconnect=self._reconnect)
            elif not isinstance(config, SocketConfig):
                raise TypeError("config must be a stareys.SocketConfig or None")
            store_path = self._store_path or (self.session / "stareys.sqlite3")
            try:
                engine, auth_state = await WhatsAppClient.from_auth_folder(
                    str(self.session), config=config, store_path=str(store_path)
                )
            except Exception as exc:
                raise RuntimeStartError(f"could not start the engine: {exc}") from exc
            self._engine = engine
            self._auth_state = auth_state
            self._queue = asyncio.Queue(maxsize=self._event_queue_size)
            self._dropped = 0
            self._connected = False
            self._unmapped_seen.clear()
            self._unmapped_events.clear()
            self._stopped = asyncio.Event()
            self._register_engine_listeners(engine)
            self._dispatcher_task = asyncio.create_task(
                self._dispatch_loop(), name="stareys-dispatcher"
            )
            if self._auto_connect:
                self._connect_task = asyncio.create_task(
                    self._connect_background(engine), name="stareys-connect"
                )
            self._info = {
                "engine": "pyleys",
                "pyleys": engine_version,
                "python": platform.python_version(),
            }
            self._logger.info(
                "client started (session=%s, engine=pyleys %s)",
                self.session,
                engine_version,
            )
            return self
        except BaseException:
            self._engine = None
            self._queue = None
            self._auth_state = None
            self._info = {}
            if engine is not None:
                with contextlib.suppress(Exception):
                    await engine.destroy()
            raise
        finally:
            self._starting = False

    def _register_engine_listeners(self, engine: "WhatsAppClient") -> None:
        from .events import UPSTREAM_TO_EVENTS

        names = set(UPSTREAM_TO_EVENTS) | set(_EXTRA_UPSTREAM)
        names |= {name for name in self._raw_handlers if name}
        for name in sorted(names):

            async def listener(payload: Any, _name: str = name) -> None:
                await self._handle_engine_event(_name, payload)

            engine.on(name, listener)

        async def save_creds(_creds: Any) -> None:
            auth_state = self._auth_state
            if auth_state is None:
                return
            try:
                await auth_state.save_creds()
            except Exception as exc:  # saving must not stop event delivery
                self._logger.warning("could not save credentials: %s", exc)

        engine.on("creds.update", save_creds)

    async def _connect_background(self, engine: "WhatsAppClient") -> None:
        try:
            await engine.connect()
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            self._logger.warning("connection attempt failed: %s", exc)
            if self._reconnect:
                engine.socket._schedule_auto_reconnect()

    async def stop(self, timeout: float = 10.0) -> None:
        """Close the connection, stop dispatching, and release the engine.

        Safe to call more than once and safe to call from a handler. ``timeout``
        is the wait in seconds for the engine to close.
        """
        if isinstance(timeout, bool) or not isinstance(timeout, (int, float)):
            raise TypeError("timeout must be a number")
        if timeout <= 0:
            raise ValueError("timeout must be greater than 0")
        engine = self._engine
        if engine is None:
            if self._starting:
                raise ClientStateError("client is still starting; await client.start() first")
            return
        self._engine = None
        self._logger.info("stopping client")
        connect_task = self._connect_task
        self._connect_task = None
        if connect_task is not None and not connect_task.done():
            connect_task.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await connect_task
        task = self._dispatcher_task
        self._dispatcher_task = None
        if task is not None and task is not asyncio.current_task():
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task
        queue = self._queue
        self._queue = None
        if queue is not None:
            with contextlib.suppress(Exception):
                queue.put_nowait(None)
        try:
            await asyncio.wait_for(engine.destroy(), timeout=timeout)
        except asyncio.TimeoutError:
            self._logger.warning("engine did not close within %s seconds", timeout)
        except Exception as exc:
            self._logger.debug("engine shutdown failed: %s", exc)
        finally:
            self._auth_state = None
            self._connected = False
            stopped = self._stopped
            if stopped is not None and not stopped.is_set():
                stopped.set()

    async def connect(self) -> None:
        """Connect the running client and wait for the transport handshake.

        The outcome arrives through ``connection.update`` events. With
        ``auto_connect=True``, ``start()`` already starts this in the
        background.
        """
        await self._require_engine().connect()

    async def disconnect(self) -> None:
        """Close the current connection but keep the client running.

        No reconnect is attempted until ``connect()`` is called again.
        """
        engine = self._require_engine()
        self._connected = False
        await engine.disconnect()

    async def request_pairing_code(
        self, phone_number: str, custom_code: str | None = None
    ) -> str:
        """Ask WhatsApp for a pairing code to enter on the phone.

        The phone number is the full international number without ``+`` or
        spaces (for example ``"628123456789"``). The client must be running
        and connecting (call ``start()`` first). Returns the 8-character code
        and also dispatches ``Events.PAIRING_CODE`` to its handlers.

        A wrong input type raises ``TypeError``; an empty number, a number
        with non-digit characters, or a ``custom_code`` that is not 8
        characters long raises ``ValueError``. Custom codes are not supported
        by the engine: a valid ``custom_code`` raises ``NotImplementedError``.
        """
        if not isinstance(phone_number, str):
            raise TypeError("phone_number must be a string")
        if not phone_number.strip():
            raise ValueError("phone_number must not be empty")
        if not phone_number.isdigit():
            raise ValueError(
                "phone_number must contain digits only (international format without + or spaces)"
            )
        if custom_code is not None:
            if not isinstance(custom_code, str):
                raise TypeError("custom_code must be a string or None")
            if len(custom_code) != 8:
                raise ValueError("custom_code must be exactly 8 characters")
            raise NotImplementedError("custom pairing codes are not supported by the engine")
        engine = self._require_engine()
        try:
            code = await engine.request_pairing_code(phone_number)
        except Exception as exc:
            raise BridgeCallError(f"request_pairing_code failed: {exc}") from exc
        if code is None:
            raise ClientStateError("this session is already linked; no pairing code is needed")
        code = str(code)
        await self._run_calls(
            [
                (Events.PAIRING_CODE, handler, PairingCodeUpdate(code=code, phone_number=phone_number))
                for handler in self._handlers.get(Events.PAIRING_CODE, ())
            ]
        )
        return code

    # ------------------------------------------------------------------ messaging
    async def send_message(
        self,
        jid: str,
        text: str,
        *,
        quoted: "Message | MessageEvent | Mapping[str, Any] | None" = None,
    ) -> Message:
        """Send a text message to a chat and return the sent message.

        ``jid`` is the chat JID, for example
        ``"628123456789@s.whatsapp.net"`` or ``"...@g.us"``. ``quoted``
        optionally quotes an earlier message: pass a :class:`Message`, a
        :class:`MessageEvent` (its first message is quoted) or a raw WAMessage
        mapping. The client must be running and logged in.
        """
        self._check_jid(jid)
        if not isinstance(text, str):
            raise TypeError("text must be a string")
        if not text:
            raise ValueError("text must not be empty")
        return await self._send_content("send_message", jid, {"text": text}, quoted=quoted)

    async def reply(
        self,
        message: "Message | MessageEvent | Mapping[str, Any]",
        text: str,
    ) -> Message:
        """Reply to a message with text, quoting it in the same chat.

        ``message`` is a :class:`Message`, a :class:`MessageEvent` (its first
        message is quoted) or a raw WAMESSAGE mapping with a
        ``key.remoteJid``. Returns the sent message.
        """
        raw = self._quoted_raw(message, required=True)
        if raw is None:
            raise ValueError("message to reply to is missing")
        key = raw.get("key")
        remote_jid = key.get("remoteJid") if isinstance(key, Mapping) else None
        if not isinstance(remote_jid, str) or not remote_jid:
            raise ValueError("message has no key.remoteJid to reply to")
        return await self.send_message(remote_jid, text, quoted=raw)

    async def send(
        self,
        jid: str,
        content: Mapping[str, Any],
        *,
        quoted: "Message | MessageEvent | Mapping[str, Any] | None" = None,
        **options: Any,
    ) -> Message:
        """Send any engine message content and return the sent message.

        ``content`` is one engine content mapping, for example
        ``{"buttons": {...}}``, ``{"list": {...}}``, ``{"poll": {...}}``,
        ``{"reaction": {"key": key, "text": "👍"}}``, ``{"edit": ...}`` or
        ``{"delete": key}``. Extra keyword arguments go to the engine send
        options (for example ``mentions=...`` or ``view_once=True``).
        """
        self._check_jid(jid)
        if not isinstance(content, Mapping):
            raise TypeError("content must be a mapping")
        return await self._send_content("send", jid, content, quoted=quoted, **options)

    async def _send_content(
        self,
        operation: str,
        jid: str,
        content: Mapping[str, Any],
        *,
        quoted: "Message | MessageEvent | Mapping[str, Any] | None" = None,
        **options: Any,
    ) -> Message:
        payload = dict(content)
        if "reaction" in payload and isinstance(payload["reaction"], Mapping):
            reaction = dict(payload["reaction"])
            reaction["key"] = self._engine_key(reaction.get("key"))
            payload["reaction"] = reaction
        if "edit" in payload and isinstance(payload["edit"], Mapping):
            edit = dict(payload["edit"])
            edit["key"] = self._engine_key(edit.get("key"))
            payload["edit"] = edit
        for name in ("delete", "pin"):
            if name in payload:
                payload[name] = self._engine_key(payload[name])
        if quoted is not None:
            options["quoted"] = self._engine_quoted(quoted)
        engine = self._require_engine()
        try:
            message_id = await engine.send_message(jid, payload, **options)
        except Exception as exc:
            raise BridgeCallError(f"{operation} failed: {exc}") from exc
        return self._sent_message(jid, message_id, payload)

    def _sent_message(self, jid: str, message_id: Any, content: Mapping[str, Any]) -> Message:
        raw = {
            "key": {"remoteJid": jid, "fromMe": True, "id": str(message_id) if message_id else None},
            "message": {},
            "messageTimestamp": int(time.time()),
        }
        if isinstance(content.get("text"), str):
            raw["message"] = {"conversation": content["text"]}
        elif isinstance(content.get("native_flow"), Mapping):
            flow = content["native_flow"]
            if isinstance(flow.get("text"), str):
                raw["message"] = {"extendedTextMessage": {"text": flow["text"]}}
        return Message.from_raw(raw)

    # ------------------------------------------------------------------ media
    async def send_image(
        self,
        jid: str,
        image: MediaSource,
        *,
        caption: str | None = None,
        mimetype: str | None = None,
        quoted: "Message | MessageEvent | Mapping[str, Any] | None" = None,
    ) -> Message:
        """Send an image from a local file path or bytes. Returns the sent message."""
        return await self._send_media("image", jid, image, caption=caption, mimetype=mimetype, quoted=quoted)

    async def send_video(
        self,
        jid: str,
        video: MediaSource,
        *,
        caption: str | None = None,
        mimetype: str | None = None,
        ptv: bool = False,
        quoted: "Message | MessageEvent | Mapping[str, Any] | None" = None,
    ) -> Message:
        """Send a video from a local file path or bytes. Returns the sent message.

        Set ``ptv=True`` to send it as a round video note.
        """
        return await self._send_media(
            "video", jid, video, caption=caption, mimetype=mimetype, ptv=ptv, quoted=quoted
        )

    async def send_audio(
        self,
        jid: str,
        audio: MediaSource,
        *,
        mimetype: str | None = None,
        quoted: "Message | MessageEvent | Mapping[str, Any] | None" = None,
    ) -> Message:
        """Send an audio file from a local file path or bytes. Returns the sent message."""
        return await self._send_media("audio", jid, audio, mimetype=mimetype, quoted=quoted)

    async def send_document(
        self,
        jid: str,
        document: MediaSource,
        *,
        filename: str | None = None,
        mimetype: str | None = None,
        caption: str | None = None,
        quoted: "Message | MessageEvent | Mapping[str, Any] | None" = None,
    ) -> Message:
        """Send a document from a local file path or bytes. Returns the sent message.

        ``filename`` is the name shown in WhatsApp. For a file path it defaults
        to the file name. ``mimetype`` defaults to a guess from the file name, or
        ``application/octet-stream`` when the guess fails.
        """
        return await self._send_media(
            "document",
            jid,
            document,
            filename=filename,
            mimetype=mimetype,
            caption=caption,
            quoted=quoted,
        )

    async def send_sticker(
        self,
        jid: str,
        sticker: MediaSource,
        *,
        mimetype: str | None = None,
        quoted: "Message | MessageEvent | Mapping[str, Any] | None" = None,
    ) -> Message:
        """Send a sticker (WebP) from a local file path or bytes. Returns the sent message."""
        return await self._send_media("sticker", jid, sticker, mimetype=mimetype, quoted=quoted)

    async def _send_media(
        self,
        kind: str,
        jid: str,
        source: MediaSource,
        *,
        caption: str | None = None,
        filename: str | None = None,
        mimetype: str | None = None,
        ptv: bool = False,
        quoted: "Message | MessageEvent | Mapping[str, Any] | None" = None,
    ) -> Message:
        self._check_jid(jid)
        if kind not in _MEDIA_KINDS:
            raise ValueError(f"unknown media kind: {kind!r}")
        if caption is not None:
            if not isinstance(caption, str):
                raise TypeError("caption must be a string or None")
            caption = caption or None
        if filename is not None:
            if not isinstance(filename, str):
                raise TypeError("filename must be a string or None")
            if not filename.strip():
                raise ValueError("filename must not be empty")
        if mimetype is not None:
            if not isinstance(mimetype, str):
                raise TypeError("mimetype must be a string or None")
            if not mimetype.strip():
                raise ValueError("mimetype must not be empty")
        value, path_name = self._media_source(source)
        if kind == "document" and filename is None:
            filename = path_name
        if mimetype is None:
            mimetype = mimetypes.guess_type(filename or path_name or "")[0]
        if kind == "document" and not mimetype:
            mimetype = "application/octet-stream"
        options: dict[str, Any] = {}
        if caption is not None:
            options["caption"] = caption
        if mimetype is not None:
            options["mimetype"] = mimetype
        if kind == "document" and filename is not None:
            options["filename"] = filename
        if kind == "video" and ptv:
            options["ptv"] = True
        message = await self._send_content(
            f"send_{kind}", jid, {kind: value}, quoted=quoted, **options
        )
        if caption is not None:
            raw = dict(message.raw)
            raw["message"] = {f"{kind}Message": {"caption": caption}}
            message = Message.from_raw(raw)
        return message

    @staticmethod
    def _media_source(source: MediaSource) -> tuple[Any, str | None]:
        if isinstance(source, (bytes, bytearray, memoryview)):
            data = bytes(source)
            if not data:
                raise ValueError("media source is empty")
            return data, None
        if isinstance(source, (str, os.PathLike)):
            path = Path(source)
            if not path.exists():
                raise FileNotFoundError(str(path))
            if path.is_dir():
                raise IsADirectoryError(str(path))
            if path.stat().st_size == 0:
                raise ValueError("media source is empty")
            return path, path.name
        raise TypeError(
            "media source must be a file path or bytes, " f"got {type(source).__name__}"
        )

    # ------------------------------------------------------------------ web buttons and rich HTML
    async def send_buttons(
        self,
        jid: str,
        text: str,
        buttons: "list[Mapping[str, Any]]",
        *,
        header: str | None = None,
        footer: str | None = None,
        quoted: "Message | MessageEvent | Mapping[str, Any] | None" = None,
    ) -> Message:
        """Send an interactive native-flow message with reply buttons.

        ``buttons`` is a non-empty list. The short form is a mapping with
        ``id`` and ``text`` (or ``label``); it becomes a ``quick_reply`` button
        and the user's tap arrives as the message text (its id). The raw form
        is a mapping with ``name`` and optional ``params``, for example
        ``{"name": "single_select", "params": {...}}``.
        """
        self._check_jid(jid)
        if not isinstance(text, str):
            raise TypeError("text must be a string")
        if not text:
            raise ValueError("text must not be empty")
        for name, value in (("header", header), ("footer", footer)):
            if value is not None and not isinstance(value, str):
                raise TypeError(f"{name} must be a string or None")
        if not isinstance(buttons, (list, tuple)):
            raise TypeError("buttons must be a list")
        if not buttons:
            raise ValueError("buttons must not be empty")
        normalized: list[dict[str, Any]] = []
        for item in buttons:
            if not isinstance(item, Mapping):
                raise TypeError("each button must be a mapping")
            if "name" in item:
                name = item.get("name")
                if not isinstance(name, str) or not name:
                    raise ValueError("button name must be a non-empty string")
                params = item.get("params")
                if params is not None and not isinstance(params, Mapping):
                    raise TypeError("button params must be a mapping")
                entry: dict[str, Any] = {"name": name}
                if params is not None:
                    entry["params"] = dict(params)
                normalized.append(entry)
                continue
            button_id = item.get("id")
            label = item.get("text", item.get("label"))
            if not isinstance(button_id, str) or not button_id:
                raise ValueError("each reply button needs a non-empty id")
            if not isinstance(label, str) or not label:
                raise ValueError("each reply button needs non-empty text")
            normalized.append(
                {
                    "name": "quick_reply",
                    "params": {"display_text": label, "id": button_id},
                }
            )
        flow: dict[str, Any] = {"text": text, "buttons": normalized}
        if header:
            flow["header"] = header
        if footer:
            flow["footer"] = footer
        return await self._send_content("send_buttons", jid, {"native_flow": flow}, quoted=quoted)

    async def send_rich_html(
        self,
        jid: str,
        html: str,
        *,
        title: str = "",
        quoted: "Message | MessageEvent | Mapping[str, Any] | None" = None,
        force_forwarded: bool = True,
    ) -> Message:
        """Send a web-view card built from HTML, with a text fallback on old devices.

        ``html`` must be non-empty and at most 256 KiB. ``title`` is optional.
        Older WhatsApp clients may show no card; test on the target phone.
        """
        self._check_jid(jid)
        if not isinstance(html, str):
            raise TypeError("html must be a string")
        if not html:
            raise ValueError("html must not be empty")
        if len(html.encode("utf-8")) > 256 * 1024:
            raise ValueError("html must be at most 256 KiB")
        if not isinstance(title, str):
            raise TypeError("title must be a string")
        if not isinstance(force_forwarded, bool):
            raise TypeError("force_forwarded must be a bool")
        content = {
            "rich_html": {
                "html": html,
                "title": title,
                "force_forwarded": force_forwarded,
            }
        }
        return await self._send_content("send_rich_html", jid, content, quoted=quoted)

    # ------------------------------------------------------------------ message actions
    def _key_and_jid(
        self,
        value: Any,
        jid: str | None = None,
    ) -> tuple[str, dict[str, Any]]:
        raw = self._quoted_raw(value, required=True)
        if raw is None:
            raise ValueError("message key is missing")
        key = raw.get("key") if isinstance(raw.get("key"), Mapping) else raw
        if not isinstance(key, Mapping):
            raise TypeError("message key must be a mapping")
        remote_jid = jid or key.get("remoteJid") or key.get("remote_jid")
        if not isinstance(remote_jid, str) or not remote_jid:
            raise ValueError("message key needs remoteJid")
        self._check_jid(remote_jid)
        raw_key = dict(key)
        raw_key["remoteJid"] = remote_jid
        return remote_jid, raw_key

    async def react(
        self,
        message: "Message | MessageEvent | MessageKey | Mapping[str, Any]",
        emoji: str,
        *,
        jid: str | None = None,
    ) -> Message:
        """Add a reaction to a message. An empty ``emoji`` removes the reaction."""
        if not isinstance(emoji, str):
            raise TypeError("emoji must be a string")
        remote_jid, key = self._key_and_jid(message, jid)
        return await self._send_content(
            "react", remote_jid, {"reaction": {"key": key, "text": emoji}}
        )

    async def edit_message(
        self,
        message: "Message | MessageEvent | MessageKey | Mapping[str, Any]",
        text: str,
        *,
        jid: str | None = None,
    ) -> Message:
        """Edit a sent text message."""
        if not isinstance(text, str):
            raise TypeError("text must be a string")
        if not text:
            raise ValueError("text must not be empty")
        remote_jid, key = self._key_and_jid(message, jid)
        return await self._send_content(
            "edit_message", remote_jid, {"edit": {"key": key, "text": text}}
        )

    async def delete_message(
        self,
        message: "Message | MessageEvent | MessageKey | Mapping[str, Any]",
        *,
        jid: str | None = None,
    ) -> Message:
        """Revoke a sent message for everyone."""
        remote_jid, key = self._key_and_jid(message, jid)
        return await self._send_content("delete_message", remote_jid, {"delete": key})

    async def mark_read(
        self,
        messages: Any,
    ) -> None:
        """Send read receipts for one message or a list of messages."""
        if isinstance(messages, (Message, MessageEvent, Mapping)):
            items = [messages]
        elif isinstance(messages, (str, bytes, bytearray)) or not hasattr(messages, "__iter__"):
            raise TypeError("messages must be a message, a key, or an iterable of them")
        else:
            items = list(messages)
        if not items:
            raise ValueError("messages must not be empty")
        keys = [self._engine_key(item) for item in items]
        engine = self._require_engine()
        try:
            await engine.read_messages(keys)
        except Exception as exc:
            raise BridgeCallError(f"mark_read failed: {exc}") from exc

    async def update_profile_picture(
        self,
        jid: str,
        image: MediaSource,
    ) -> None:
        """Update the profile picture for yourself or a group."""
        self._check_jid(jid)
        value, path_name = self._media_source(image)
        engine = self._require_engine()
        try:
            await engine.update_profile_picture(jid, value)
        except Exception as exc:
            raise BridgeCallError(f"update_profile_picture failed: {exc}") from exc

    async def remove_profile_picture(self, jid: str) -> None:
        """Remove the profile picture for yourself or a group."""
        self._check_jid(jid)
        engine = self._require_engine()
        try:
            await engine.remove_profile_picture(jid)
        except Exception as exc:
            raise BridgeCallError(f"remove_profile_picture failed: {exc}") from exc

    async def group_metadata(self, jid: str) -> Any:
        """Fetch metadata for a group."""
        self._check_jid(jid)
        engine = self._require_engine()
        try:
            return await engine.socket.group_metadata(jid)
        except Exception as exc:
            raise BridgeCallError(f"group_metadata failed: {exc}") from exc

    async def leave_group(self, jid: str) -> None:
        """Leave a group."""
        self._check_jid(jid)
        engine = self._require_engine()
        try:
            await engine.leave_group(jid)
        except Exception as exc:
            raise BridgeCallError(f"leave_group failed: {exc}") from exc

    async def update_group_subject(self, jid: str, subject: str) -> None:
        self._check_jid(jid)
        engine = self._require_engine()
        try:
            await engine.update_group_subject(jid, subject)
        except Exception as exc:
            raise BridgeCallError(f"update_group_subject failed: {exc}") from exc

    async def update_group_description(self, jid: str, description: str | None = None) -> None:
        self._check_jid(jid)
        engine = self._require_engine()
        try:
            await engine.update_group_description(jid, description)
        except Exception as exc:
            raise BridgeCallError(f"update_group_description failed: {exc}") from exc

    async def update_group_setting(
        self, jid: str, setting: str
    ) -> None:
        self._check_jid(jid)
        engine = self._require_engine()
        try:
            await engine.update_group_setting(jid, setting)
        except Exception as exc:
            raise BridgeCallError(f"update_group_setting failed: {exc}") from exc

    async def update_group_participants(
        self, jid: str, participants: list[str], action: str
    ) -> Any:
        self._check_jid(jid)
        engine = self._require_engine()
        try:
            return await engine.update_group_participants(jid, participants, action)
        except Exception as exc:
            raise BridgeCallError(f"update_group_participants failed: {exc}") from exc

    async def profile_picture_url(
        self,
        jid: str,
        *,
        picture_type: str = "preview",
        timeout_s: float = 20.0,
        update_store: bool = True,
    ) -> str | None:
        self._check_jid(jid)
        engine = self._require_engine()
        try:
            return await engine.profile_picture_url(
                jid, picture_type=picture_type, timeout_s=timeout_s, update_store=update_store
            )
        except Exception as exc:
            raise BridgeCallError(f"profile_picture_url failed: {exc}") from exc

    async def send_ptv(
        self,
        jid: str,
        video: MediaSource,
        *,
        caption: str | None = None,
        mimetype: str | None = None,
        quoted: "Message | MessageEvent | Mapping[str, Any] | None" = None,
    ) -> Message:
        """Send a video as a round video note (PTV)."""
        return await self.send_video(
            jid, video, caption=caption, mimetype=mimetype, quoted=quoted, ptv=True
        )

    async def download_media(
        self,
        message: "Message | MessageEvent | Mapping[str, Any]",
        *,
        max_bytes: int | None = None,
        timeout_s: float = 30.0,
    ) -> bytes:
        """Download and decrypt the media of a message. Returns the bytes."""
        if max_bytes is not None:
            if isinstance(max_bytes, bool) or not isinstance(max_bytes, int):
                raise TypeError("max_bytes must be an int or None")
            if max_bytes < 1:
                raise ValueError("max_bytes must be at least 1")
        if isinstance(timeout_s, bool) or not isinstance(timeout_s, (int, float)):
            raise TypeError("timeout_s must be a number")
        if timeout_s <= 0:
            raise ValueError("timeout_s must be greater than 0")
        from google.protobuf.json_format import ParseDict

        from ._engine.messages import WAMessage
        from ._engine.proto import WAProto_pb2

        raw = self._quoted_raw(message, required=True)
        proto = None
        if isinstance(message, WAMessage) and message.message is not None:
            proto = message.message
        else:
            content = raw.get("message") if raw is not None else None
            if not isinstance(content, Mapping) or not content:
                raise ValueError("message has no message content to download")
            proto = WAProto_pb2.Message()
            ParseDict(dict(content), proto, ignore_unknown_fields=True)
        engine = self._require_engine()
        options: dict[str, Any] = {"timeout_s": timeout_s}
        if max_bytes is not None:
            options["max_bytes"] = max_bytes
        try:
            data = await engine.download_message_media(proto, **options)
        except Exception as exc:
            raise BridgeCallError(f"download_media failed: {exc}") from exc
        return bytes(data)

    # ------------------------------------------------------------------ presence and calls
    async def send_typing(self, jid: str, typing: bool = True) -> None:
        """Show or hide the typing indicator in a chat."""
        self._check_jid(jid)
        if not isinstance(typing, bool):
            raise TypeError("typing must be a bool")
        engine = self._require_engine()
        try:
            await engine.set_typing(jid, typing=typing)
        except Exception as exc:
            raise BridgeCallError(f"send_typing failed: {exc}") from exc

    async def send_recording(self, jid: str, recording: bool = True) -> None:
        """Show or hide the voice-note recording indicator in a chat."""
        self._check_jid(jid)
        if not isinstance(recording, bool):
            raise TypeError("recording must be a bool")
        engine = self._require_engine()
        try:
            await engine.set_recording(jid, recording=recording)
        except Exception as exc:
            raise BridgeCallError(f"send_recording failed: {exc}") from exc

    async def reject_call(
        self,
        call: "str | Mapping[str, Any]",
        call_from: str | None = None,
        *,
        call_creator: str | None = None,
    ) -> None:
        """Reject an incoming call.

        ``call`` is a call id or a mapping with ``id`` and ``from`` fields.
        Use ``call_creator`` for calls from a phone number when the caller is a LID.
        """
        if isinstance(call, Mapping):
            data = dict(call)
            if call_from is None:
                call_from = data.get("callCreator") or data.get("call_creator") or data.get("from")
            if call_creator is None:
                call_creator = data.get("callCreator") or data.get("call_creator")
            call = data.get("id")
        if not isinstance(call, str) or not call:
            raise ValueError("call id must be a non-empty string")
        if call_from is not None:
            if not isinstance(call_from, str):
                raise TypeError("call_from must be a string or None")
            if not call_from:
                raise ValueError("call_from must not be empty")
        if call_creator is not None:
            if not isinstance(call_creator, str):
                raise TypeError("call_creator must be a string or None")
            if not call_creator:
                raise ValueError("call_creator must not be empty")
        engine = self._require_engine()
        try:
            await engine.reject_call(call, call_from, call_creator=call_creator)
        except Exception as exc:
            raise BridgeCallError(f"reject_call failed: {exc}") from exc

    # ------------------------------------------------------------------ helpers
    @staticmethod
    def _check_jid(jid: Any) -> None:
        if not isinstance(jid, str):
            raise TypeError("jid must be a string")
        if not jid.strip():
            raise ValueError("jid must not be empty")

    @staticmethod
    def _quoted_raw(
        value: "Message | MessageEvent | Mapping[str, Any] | None",
        *,
        required: bool = False,
    ) -> dict[str, Any] | None:
        if value is None:
            if required:
                raise ValueError("message to reply to is missing")
            return None
        if isinstance(value, MessageEvent):
            if not value.messages:
                raise ValueError("MessageEvent has no message to quote")
            value = value.messages[0]
        if isinstance(value, Message):
            raw = dict(value.raw)
        elif isinstance(value, Mapping):
            raw = dict(value)
        else:
            raise TypeError(
                "expected a Message, MessageEvent or raw WAMESSAGE mapping, "
                f"got {type(value).__name__}"
            )
        if not raw:
            raise ValueError("message has no raw payload")
        return raw

    def _engine_key(self, value: Any) -> Any:
        from ._engine.messages import WAMessageKey

        if isinstance(value, WAMessageKey):
            return value
        if value is None:
            raise ValueError("message key is missing")
        raw = self._quoted_raw(value)
        if raw is None:
            raise ValueError("message key is missing")
        key = raw.get("key") if isinstance(raw.get("key"), Mapping) else raw
        if not isinstance(key, Mapping):
            raise TypeError("message key must be a mapping")
        remote_jid = key.get("remoteJid") or key.get("remote_jid")
        message_id = key.get("id")
        if not isinstance(remote_jid, str) or not remote_jid:
            raise ValueError("message key needs remoteJid")
        if not isinstance(message_id, str) or not message_id:
            raise ValueError("message key needs id")
        participant = key.get("participant")
        return WAMessageKey(
            remote_jid=remote_jid,
            id=message_id,
            from_me=bool(key.get("fromMe", False)),
            participant=participant if isinstance(participant, str) else None,
        )

    def _engine_quoted(self, value: Any) -> Any:
        from google.protobuf.json_format import ParseDict

        from ._engine.messages import WAMessage
        from ._engine.proto import WAProto_pb2

        if isinstance(value, (WAMessage,)) or value.__class__.__name__ == "WAMessageKey":
            return value
        raw = self._quoted_raw(value)
        if raw is None:
            raise ValueError("message to quote is missing")
        key = self._engine_key(raw)
        message_data = raw.get("message")
        if isinstance(message_data, Mapping) and message_data:
            try:
                proto = WAProto_pb2.Message()
                ParseDict(dict(message_data), proto, ignore_unknown_fields=True)
                timestamp = raw.get("messageTimestamp")
                if not isinstance(timestamp, int) or isinstance(timestamp, bool):
                    timestamp = 0
                return WAMessage(
                    key=key,
                    message_timestamp=timestamp,
                    message=proto,
                    push_name=raw.get("pushName") if isinstance(raw.get("pushName"), str) else None,
                )
            except Exception:
                pass
        return key

    def _require_engine(self) -> "WhatsAppClient":
        engine = self._engine
        if engine is None:
            raise ClientStateError("client is not running; call await client.start() first")
        return engine

    def run(self) -> None:
        """Start the client and block until it stops or is interrupted."""
        try:
            asyncio.run(self._run_until_stopped())
        except KeyboardInterrupt:
            pass

    async def _run_until_stopped(self) -> None:
        await self.start()
        try:
            stopped = self._stopped
            if stopped is not None:
                await stopped.wait()
        finally:
            await self.stop()

    async def __aenter__(self) -> "Client":
        return await self.start()

    async def __aexit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        await self.stop()

    # ------------------------------------------------------------------ dispatcher
    async def _handle_engine_event(self, name: str, payload: Any) -> None:
        """Convert one engine event and put it on the Stareys event queue."""
        queue = self._queue
        if queue is None:
            return
        data = upstream_payload(name, payload)
        text = raw_text(name, data)
        event = RawEvent(name=name, data=data, raw=text if text is not None else "null")
        if queue.full():
            self._dropped += 1
            with contextlib.suppress(asyncio.QueueEmpty):
                queue.get_nowait()
        queue.put_nowait(event)

    async def _dispatch_loop(self) -> None:
        try:
            while True:
                queue = self._queue
                if queue is None:
                    return
                raw = await queue.get()
                if raw is None:
                    return
                await self._dispatch(raw)
        except asyncio.CancelledError:
            raise
        except Exception:
            self._logger.exception("event dispatcher stopped after an unexpected error")

    async def _dispatch(self, raw: RawEvent) -> None:
        name = raw.name
        payload = raw.data

        calls: list[tuple[str, Handler, Any]] = []
        for handler in self._raw_handlers.get(name, ()):
            calls.append((f"raw:{name}", handler, raw))
        for handler in self._raw_handlers.get(None, ()):
            calls.append(("raw:*", handler, raw))

        mapped = events_for_upstream(name)
        targets: list[tuple[str, Any]] = []
        # Derived events are added conditionally below, not on every update.
        for event_id in mapped:
            if event_id in DERIVED_EVENTS:
                continue
            targets.append((event_id, self._convert(event_id, name, payload)))
        if name == "connection.update" and isinstance(payload, dict):
            connection = payload.get("connection")
            if connection == "open":
                self._connected = True
                targets.append((Events.CONNECTED, self._convert(Events.CONNECTED, name, payload)))
            elif connection == "close":
                self._connected = False
                targets.append((Events.DISCONNECTED, self._convert(Events.DISCONNECTED, name, payload)))
            if isinstance(payload.get("qr"), str) and payload["qr"]:
                targets.append((Events.QR_CODE, QrCodeUpdate.from_raw(payload)))
        if not mapped:
            # Upstream event without a Stareys mapping: count it, warn once, and
            # deliver it to Events.UNKNOWN handlers. It is never dropped silently.
            self._unmapped_events[name] = self._unmapped_events.get(name, 0) + 1
            if name not in self._unmapped_seen:
                self._unmapped_seen.add(name)
                self._logger.warning(
                    "upstream event %r has no Stareys mapping; delivering as %s", name, Events.UNKNOWN
                )
            targets.append((Events.UNKNOWN, raw))

        for event_id, target in targets:
            self._logger.debug("event %s (from %s)", event_id, name)
            for handler in self._handlers.get(event_id, ()):
                calls.append((event_id, handler, target))

        await self._run_calls(calls)

    async def _run_calls(self, calls: list[tuple[str, Handler, Any]]) -> None:
        for label, handler, argument in calls:
            try:
                result = handler(argument)
                if inspect.isawaitable(result):
                    await result
            except asyncio.CancelledError:
                raise
            except Exception:
                self._logger.exception(
                    "handler %s failed for %s", getattr(handler, "__qualname__", handler), label
                )

    def _convert(self, event_id: str, upstream: str, payload: Any) -> Any:
        try:
            return convert_event(event_id, payload)
        except Exception:
            self._logger.exception(
                "conversion failed for %s (upstream %s); delivering the raw payload", event_id, upstream
            )
            return Event(event=event_id, payload=payload, raw=payload)


__all__ = ["Client"]
