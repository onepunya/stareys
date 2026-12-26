"""Offline checks for media messages.

Covers ``send_image``, ``send_video``, ``send_audio``, ``send_document`` and
``send_sticker`` without a WhatsApp connection:

* source handling: file path, ``pathlib.Path``, bytes / bytearray / memoryview;
  missing file, directory and empty source errors;
* payload preparation: MIME guess, explicit MIME, caption handling, file name
  default for documents, engine key conversion for quotes;
* validation of JIDs, captions, file names and MIME types;
* engine wiring and error propagation on an unpaired socket.

A successful media send needs a paired session and is not covered here.

Run from the repository root:

    .venv/bin/python -m pytest -q
"""

from __future__ import annotations

import json
import logging
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from stareys import BridgeCallError, Client, ClientStateError  # noqa: E402
from stareys.types import message_event_from_raw  # noqa: E402

FIXTURE_FILE = Path(__file__).resolve().parent / "fixtures" / "event_payloads.json"
FIXTURES = json.loads(FIXTURE_FILE.read_text(encoding="utf-8"))
EVENT = message_event_from_raw(FIXTURES["messages.upsert"])
JID = "628123456789@s.whatsapp.net"

quiet = logging.getLogger("stareys.media_test")
quiet.setLevel(logging.CRITICAL + 1)
quiet.addHandler(logging.NullHandler())


class FakeMediaEngine:
    def __init__(self) -> None:
        self.sent: list[tuple[str, dict[str, Any], dict[str, Any]]] = []

    async def send_message(self, jid: str, content: dict[str, Any], **options: Any) -> str:
        self.sent.append((jid, content, options))
        return "MEDIA1"

    async def destroy(self) -> None:
        return None


class MediaSourceTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="stareys-media-")
        self.addCleanup(self._tmp.cleanup)
        self.dir = Path(self._tmp.name)
        self.photo = self.dir / "photo.jpg"
        self.photo.write_bytes(b"\xff\xd8\xff\xe0fake-jpeg")
        self.empty = self.dir / "empty.bin"
        self.empty.write_bytes(b"")

    def test_path_source(self) -> None:
        value, name = Client._media_source(self.photo)
        self.assertEqual(value, self.photo)
        self.assertEqual(name, "photo.jpg")
        value, name = Client._media_source(str(self.photo))
        self.assertEqual(value, self.photo)
        self.assertEqual(name, "photo.jpg")

    def test_bytes_bytearray_memoryview(self) -> None:
        raw = b"\x00\x01\x02\xff"
        for value in (raw, bytearray(raw), memoryview(raw)):
            with self.subTest(type=type(value).__name__):
                data, name = Client._media_source(value)
                self.assertEqual(data, raw)
                self.assertIsNone(name)

    def test_source_errors(self) -> None:
        with self.assertRaises(FileNotFoundError):
            Client._media_source(self.dir / "missing.jpg")
        with self.assertRaises(IsADirectoryError):
            Client._media_source(self.dir)
        with self.assertRaises(ValueError):
            Client._media_source(self.empty)
        with self.assertRaises(ValueError):
            Client._media_source(b"")
        with self.assertRaises(TypeError):
            Client._media_source(123)  # type: ignore[arg-type]


class MediaClientTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="stareys-media-client-")
        self.addCleanup(self._tmp.cleanup)
        self.dir = Path(self._tmp.name)
        self.photo = self.dir / "photo.jpg"
        self.photo.write_bytes(b"fake-jpeg")
        self.notes = self.dir / "notes.txt"
        self.notes.write_bytes(b"hello notes")
        self.client = Client(self.dir / "session", auto_connect=False, logger=quiet)

    async def test_state_error_before_start(self) -> None:
        with self.assertRaises(ClientStateError):
            await self.client.send_image(JID, self.photo)
        with self.assertRaises(ClientStateError):
            await self.client.send_document(JID, b"data", filename="a.txt")

    async def test_jid_validation(self) -> None:
        with self.assertRaises(TypeError):
            await self.client.send_image(123, self.photo)  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            await self.client.send_sticker("", b"webp")

    async def test_argument_errors(self) -> None:
        with self.assertRaises(TypeError):
            await self.client.send_image(JID, self.photo, caption=5)  # type: ignore[arg-type]
        with self.assertRaises(TypeError):
            await self.client.send_document(JID, self.photo, filename=5)  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            await self.client.send_document(JID, self.photo, filename="  ")
        with self.assertRaises(TypeError):
            await self.client.send_image(JID, self.photo, mimetype=5)  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            await self.client.send_image(JID, self.photo, mimetype=" ")

    async def test_offline_send_fails_cleanly(self) -> None:
        await self.client.start()
        try:
            for name, call in (
                ("send_image", lambda: self.client.send_image(JID, self.photo, caption="hi")),
                ("send_video", lambda: self.client.send_video(JID, b"video")),
                ("send_audio", lambda: self.client.send_audio(JID, b"audio")),
                ("send_document", lambda: self.client.send_document(JID, b"doc", filename="doc.pdf")),
                ("send_sticker", lambda: self.client.send_sticker(JID, b"webp", quoted=EVENT)),
            ):
                with self.subTest(method=name):
                    with self.assertRaises(BridgeCallError) as caught:
                        await call()
                    # The engine may reject fake media or the missing login first.
                    self.assertIn(name, str(caught.exception))
            self.assertTrue(self.client.is_running)
        finally:
            await self.client.stop()

    async def test_media_errors_raised_before_engine(self) -> None:
        await self.client.start()
        try:
            with self.assertRaises(FileNotFoundError):
                await self.client.send_image(JID, self.dir / "missing.jpg")
            with self.assertRaises(ValueError):
                await self.client.send_audio(JID, b"")
            with self.assertRaises(BridgeCallError):
                await self.client.send_sticker(JID, b"webp")
        finally:
            await self.client.stop()

    async def test_engine_wiring_for_media_content(self) -> None:
        await self.client.start()
        try:
            engine = FakeMediaEngine()
            self.client._engine = engine
            message = await self.client.send_image(JID, self.photo, caption="look", quoted=EVENT)
            jid, content, options = engine.sent[-1]
            self.assertEqual(jid, JID)
            self.assertEqual(content, {"image": self.photo})
            self.assertEqual(options["caption"], "look")
            self.assertEqual(options["mimetype"], "image/jpeg")
            self.assertEqual(options["quoted"].key.id, "MSG1")
            self.assertEqual(message.key.id, "MEDIA1")
            self.assertEqual(message.text, "look")

            await self.client.send_document(JID, self.notes)
            _, content, options = engine.sent[-1]
            self.assertEqual(content, {"document": self.notes})
            self.assertEqual(options["filename"], "notes.txt")
            self.assertEqual(options["mimetype"], "text/plain")

            await self.client.send_document(JID, b"opaque")
            _, content, options = engine.sent[-1]
            self.assertEqual(content, {"document": b"opaque"})
            self.assertNotIn("filename", options)
            self.assertEqual(options["mimetype"], "application/octet-stream")

            await self.client.send_document(JID, b"opaque", filename="data.bin", mimetype="application/x-custom")
            _, content, options = engine.sent[-1]
            self.assertEqual(options["filename"], "data.bin")
            self.assertEqual(options["mimetype"], "application/x-custom")

            await self.client.send_video(JID, b"video", mimetype="video/mp4", caption="")
            _, content, options = engine.sent[-1]
            self.assertEqual(content, {"video": b"video"})
            self.assertEqual(options["mimetype"], "video/mp4")
            self.assertNotIn("caption", options)

            for kind in ("audio", "sticker"):
                await self.client._send_media(kind, JID, self.photo)
                _, content, options = engine.sent[-1]
                self.assertEqual(content, {kind: self.photo})
                self.assertEqual(options["mimetype"], "image/jpeg")
                self.assertNotIn("caption", options)
        finally:
            await self.client.stop()


if __name__ == "__main__":
    unittest.main()
