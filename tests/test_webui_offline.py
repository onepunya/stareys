"""Offline checks for buttons, rich HTML, message actions and presence helpers.

No WhatsApp connection is used. These tests cover:

* ``send_buttons``: quick-reply normalization, raw native-flow buttons, header
  and footer, and input validation;
* ``send_rich_html``: content mapping and validation;
* ``react``, ``edit_message``, ``delete_message``: key conversion and jid
  derivation;
* ``mark_read``, ``download_media``, ``send_typing``, ``send_recording`` and
  ``reject_call``: engine wiring, validation and error wrapping;
* button replies from native-flow messages are read as the message text.

A real send and a visible web view need a paired WhatsApp session and a phone.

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

from stareys import BridgeCallError, Client, ClientStateError, Message  # noqa: E402
from stareys.types import MessageEvent, message_event_from_raw  # noqa: E402

FIXTURE_FILE = Path(__file__).resolve().parent / "fixtures" / "event_payloads.json"
FIXTURES = json.loads(FIXTURE_FILE.read_text(encoding="utf-8"))
EVENT = message_event_from_raw(FIXTURES["messages.upsert"])
MESSAGE = EVENT.messages[0]
JID = "628123456789@s.whatsapp.net"
KEY = {"remoteJid": JID, "fromMe": True, "id": "TARGET1"}

quiet = logging.getLogger("stareys.webui_test")
quiet.setLevel(logging.CRITICAL + 1)
quiet.addHandler(logging.NullHandler())


class FakeActionEngine:
    def __init__(self, *, fail: bool = False) -> None:
        self.fail = fail
        self.sent: list[tuple[str, dict[str, Any], dict[str, Any]]] = []
        self.typing: list[tuple[str, bool]] = []
        self.recording: list[tuple[str, bool]] = []
        self.read: list[list[Any]] = []
        self.downloads: list[tuple[Any, dict[str, Any]]] = []
        self.rejected: list[tuple[Any, Any, Any]] = []

    def _check(self) -> None:
        if self.fail:
            raise RuntimeError("engine failure")

    async def send_message(self, jid: str, content: dict[str, Any], **options: Any) -> str:
        self._check()
        self.sent.append((jid, content, options))
        return "SENT1"

    async def set_typing(self, jid: str, typing: bool = True) -> None:
        self._check()
        self.typing.append((jid, typing))

    async def set_recording(self, jid: str, recording: bool = True) -> None:
        self._check()
        self.recording.append((jid, recording))

    async def read_messages(self, keys: list[Any]) -> None:
        self._check()
        self.read.append(keys)

    async def download_message_media(self, proto: Any, **options: Any) -> bytes:
        self._check()
        self.downloads.append((proto, options))
        return b"MEDIA-BYTES"

    async def reject_call(self, call_id: Any, call_from: Any = None, *, call_creator: Any = None) -> None:
        self._check()
        self.rejected.append((call_id, call_from, call_creator))

    async def destroy(self) -> None:
        return None


class WebUiClientTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="stareys-webui-")
        self.addCleanup(self._tmp.cleanup)
        self.client = Client(self._tmp.name, auto_connect=False, logger=quiet)

    async def test_state_error_before_start(self) -> None:
        with self.assertRaises(ClientStateError):
            await self.client.send_buttons(JID, "Pick", [{"id": "yes", "text": "Yes"}])
        with self.assertRaises(ClientStateError):
            await self.client.send_rich_html(JID, "<b>hi</b>")
        with self.assertRaises(ClientStateError):
            await self.client.react(KEY, "👍")
        with self.assertRaises(ClientStateError):
            await self.client.send_typing(JID)
        with self.assertRaises(ClientStateError):
            await self.client.mark_read(KEY)
        with self.assertRaises(ClientStateError):
            await self.client.download_media(MESSAGE)

    async def test_send_buttons_wiring(self) -> None:
        await self.client.start()
        engine = FakeActionEngine()
        self.client._engine = engine
        try:
            sent = await self.client.send_buttons(
                JID,
                "Choose a language",
                [{"id": "lang_en", "text": "English"}, {"id": "lang_id", "label": "Indonesia"}],
                header="Menu",
                footer="Bot",
                quoted=EVENT,
            )
            jid, content, options = engine.sent[-1]
            self.assertEqual(jid, JID)
            flow = content["native_flow"]
            self.assertEqual(flow["text"], "Choose a language")
            self.assertEqual(flow["header"], "Menu")
            self.assertEqual(flow["footer"], "Bot")
            self.assertEqual(
                flow["buttons"],
                [
                    {"name": "quick_reply", "params": {"display_text": "English", "id": "lang_en"}},
                    {"name": "quick_reply", "params": {"display_text": "Indonesia", "id": "lang_id"}},
                ],
            )
            self.assertEqual(options["quoted"].key.id, "MSG1")
            self.assertEqual(sent.key.id, "SENT1")
            self.assertEqual(sent.text, "Choose a language")

            await self.client.send_buttons(
                JID,
                "Menu",
                [
                    {"name": "single_select", "params": {"title": "Pick", "sections": []}},
                    {"name": "quick_reply"},
                ],
            )
            _, content, _ = engine.sent[-1]
            self.assertEqual(
                content["native_flow"]["buttons"],
                [
                    {"name": "single_select", "params": {"title": "Pick", "sections": []}},
                    {"name": "quick_reply"},
                ],
            )
            self.assertNotIn("header", content["native_flow"])
        finally:
            await self.client.stop()

    async def test_send_buttons_validation(self) -> None:
        await self.client.start()
        engine = FakeActionEngine()
        self.client._engine = engine
        try:
            with self.assertRaises(ValueError):
                await self.client.send_buttons(JID, "", [{"id": "a", "text": "A"}])
            with self.assertRaises(TypeError):
                await self.client.send_buttons(JID, 5, [{"id": "a", "text": "A"}])  # type: ignore[arg-type]
            with self.assertRaises(ValueError):
                await self.client.send_buttons(JID, "Pick", [])
            with self.assertRaises(TypeError):
                await self.client.send_buttons(JID, "Pick", "nope")  # type: ignore[arg-type]
            with self.assertRaises(TypeError):
                await self.client.send_buttons(JID, "Pick", ["nope"])  # type: ignore[list-item]
            with self.assertRaises(ValueError):
                await self.client.send_buttons(JID, "Pick", [{"id": "", "text": "A"}])
            with self.assertRaises(ValueError):
                await self.client.send_buttons(JID, "Pick", [{"id": "a"}])
            with self.assertRaises(ValueError):
                await self.client.send_buttons(JID, "Pick", [{"name": ""}])
            with self.assertRaises(TypeError):
                await self.client.send_buttons(JID, "Pick", [{"name": "quick_reply", "params": "x"}])  # type: ignore[list-item]
            with self.assertRaises(TypeError):
                await self.client.send_buttons(JID, "Pick", [{"id": "a", "text": "A"}], header=5)  # type: ignore[arg-type]
            self.assertEqual(engine.sent, [])
        finally:
            await self.client.stop()

    async def test_send_rich_html_wiring_and_validation(self) -> None:
        await self.client.start()
        engine = FakeActionEngine()
        self.client._engine = engine
        try:
            html = "<h1>Hello</h1>"
            await self.client.send_rich_html(JID, html, title="Card", quoted=MESSAGE)
            jid, content, options = engine.sent[-1]
            self.assertEqual(jid, JID)
            self.assertEqual(
                content,
                {"rich_html": {"html": html, "title": "Card", "force_forwarded": True}},
            )
            self.assertEqual(options["quoted"].key.id, "MSG1")

            await self.client.send_rich_html(JID, html, force_forwarded=False)
            _, content, _ = engine.sent[-1]
            self.assertIs(content["rich_html"]["force_forwarded"], False)

            with self.assertRaises(TypeError):
                await self.client.send_rich_html(JID, 5)  # type: ignore[arg-type]
            with self.assertRaises(ValueError):
                await self.client.send_rich_html(JID, "")
            with self.assertRaises(ValueError):
                await self.client.send_rich_html(JID, "x" * (256 * 1024 + 1))
            with self.assertRaises(TypeError):
                await self.client.send_rich_html(JID, html, title=5)  # type: ignore[arg-type]
            with self.assertRaises(TypeError):
                await self.client.send_rich_html(JID, html, force_forwarded=1)  # type: ignore[arg-type]
        finally:
            await self.client.stop()

    async def test_message_actions_wiring(self) -> None:
        await self.client.start()
        engine = FakeActionEngine()
        self.client._engine = engine
        try:
            await self.client.react(KEY, "👍")
            jid, content, _ = engine.sent[-1]
            self.assertEqual(jid, JID)
            self.assertEqual(content["reaction"]["text"], "👍")
            self.assertEqual(content["reaction"]["key"].remote_jid, JID)
            self.assertEqual(content["reaction"]["key"].id, "TARGET1")

            await self.client.react(MESSAGE, "")
            _, content, _ = engine.sent[-1]
            self.assertEqual(content["reaction"]["text"], "")

            await self.client.react(KEY, "🔥", jid="628999@s.whatsapp.net")
            jid, content, _ = engine.sent[-1]
            self.assertEqual(jid, "628999@s.whatsapp.net")
            self.assertEqual(content["reaction"]["key"].remote_jid, "628999@s.whatsapp.net")

            await self.client.edit_message(MESSAGE, "new text")
            jid, content, _ = engine.sent[-1]
            self.assertEqual(jid, JID)
            self.assertEqual(content["edit"]["text"], "new text")
            self.assertEqual(content["edit"]["key"].id, "MSG1")

            await self.client.delete_message(KEY)
            jid, content, _ = engine.sent[-1]
            self.assertEqual(jid, JID)
            self.assertEqual(content["delete"].id, "TARGET1")

            with self.assertRaises(TypeError):
                await self.client.react(KEY, 5)  # type: ignore[arg-type]
            with self.assertRaises(ValueError):
                await self.client.react({}, "👍")
            with self.assertRaises(ValueError):
                await self.client.edit_message(KEY, "")
            with self.assertRaises(TypeError):
                await self.client.edit_message(KEY, 5)  # type: ignore[arg-type]
            with self.assertRaises(ValueError):
                await self.client.delete_message({"key": {"id": "no-jid"}})
        finally:
            await self.client.stop()

    async def test_mark_read_and_download_wiring(self) -> None:
        await self.client.start()
        engine = FakeActionEngine()
        self.client._engine = engine
        try:
            await self.client.mark_read(KEY)
            self.assertEqual(len(engine.read[-1]), 1)
            self.assertEqual(engine.read[-1][0].id, "TARGET1")

            await self.client.mark_read([MESSAGE, KEY])
            self.assertEqual([key.id for key in engine.read[-1]], ["MSG1", "TARGET1"])

            with self.assertRaises(ValueError):
                await self.client.mark_read([])
            with self.assertRaises(TypeError):
                await self.client.mark_read("not-a-message")

            data = await self.client.download_media(MESSAGE, max_bytes=1024, timeout_s=5)
            self.assertEqual(data, b"MEDIA-BYTES")
            proto, options = engine.downloads[-1]
            self.assertEqual(proto.conversation, "hello from fixture")
            self.assertEqual(options, {"timeout_s": 5, "max_bytes": 1024})

            await self.client.download_media(MESSAGE)
            _, options = engine.downloads[-1]
            self.assertEqual(options, {"timeout_s": 30.0})

            with self.assertRaises(ValueError):
                await self.client.download_media(KEY)
            with self.assertRaises(TypeError):
                await self.client.download_media(MESSAGE, max_bytes=True)
            with self.assertRaises(ValueError):
                await self.client.download_media(MESSAGE, max_bytes=0)
            with self.assertRaises(TypeError):
                await self.client.download_media(MESSAGE, timeout_s="5")
            with self.assertRaises(ValueError):
                await self.client.download_media(MESSAGE, timeout_s=0)
        finally:
            await self.client.stop()

    async def test_presence_and_call_wiring(self) -> None:
        await self.client.start()
        engine = FakeActionEngine()
        self.client._engine = engine
        try:
            await self.client.send_typing(JID)
            await self.client.send_typing(JID, typing=False)
            self.assertEqual(engine.typing, [(JID, True), (JID, False)])

            await self.client.send_recording(JID, recording=False)
            self.assertEqual(engine.recording, [(JID, False)])

            await self.client.reject_call("CALL1", JID, call_creator="628123456789:1@s.whatsapp.net")
            self.assertEqual(engine.rejected[-1], ("CALL1", JID, "628123456789:1@s.whatsapp.net"))

            await self.client.reject_call({"id": "CALL2", "from": JID})
            self.assertEqual(engine.rejected[-1], ("CALL2", JID, None))

            with self.assertRaises(ValueError):
                await self.client.send_typing("")
            with self.assertRaises(TypeError):
                await self.client.send_typing(JID, typing="yes")  # type: ignore[arg-type]
            with self.assertRaises(ValueError):
                await self.client.send_recording("")
            with self.assertRaises(TypeError):
                await self.client.send_recording(JID, recording=1)  # type: ignore[arg-type]
            with self.assertRaises(ValueError):
                await self.client.reject_call("")
            with self.assertRaises(ValueError):
                await self.client.reject_call({"from": JID})
            with self.assertRaises(TypeError):
                await self.client.reject_call("CALL1", 5)  # type: ignore[arg-type]
            with self.assertRaises(ValueError):
                await self.client.reject_call("CALL1", "")
        finally:
            await self.client.stop()

    async def test_engine_errors_are_wrapped(self) -> None:
        await self.client.start()
        self.client._engine = FakeActionEngine(fail=True)
        try:
            for call in (
                lambda: self.client.send_buttons(JID, "Pick", [{"id": "a", "text": "A"}]),
                lambda: self.client.send_rich_html(JID, "<b>x</b>"),
                lambda: self.client.react(KEY, "👍"),
                lambda: self.client.edit_message(KEY, "new"),
                lambda: self.client.delete_message(KEY),
                lambda: self.client.mark_read(KEY),
                lambda: self.client.download_media(MESSAGE),
                lambda: self.client.send_typing(JID),
                lambda: self.client.send_recording(JID),
                lambda: self.client.reject_call("CALL1", JID),
            ):
                with self.assertRaises(BridgeCallError) as caught:
                    await call()
                self.assertIn("engine failure", str(caught.exception))
        finally:
            await self.client.stop()


class ButtonReplyTextTests(unittest.TestCase):
    def test_interactive_reply_uses_response_id(self) -> None:
        raw = {
            "key": {"remoteJid": JID, "fromMe": False, "id": "R1"},
            "message": {
                "interactiveResponseMessage": {
                    "body": {"text": "Indonesia"},
                    "nativeFlowResponseMessage": {
                        "name": "quick_reply",
                        "paramsJson": '{"id":"lang_id"}',
                        "version": 3,
                    },
                }
            },
        }
        self.assertEqual(Message.from_raw(raw).text, "lang_id")

    def test_interactive_reply_falls_back_to_body(self) -> None:
        raw = {
            "key": {"remoteJid": JID, "fromMe": False, "id": "R2"},
            "message": {
                "interactiveResponseMessage": {
                    "body": {"text": "Picked row"},
                    "nativeFlowResponseMessage": {"name": "single_select", "paramsJson": "not-json"},
                }
            },
        }
        self.assertEqual(Message.from_raw(raw).text, "Picked row")

    def test_button_and_list_reply_ids(self) -> None:
        raw = {
            "key": {"remoteJid": JID, "fromMe": False, "id": "R3"},
            "message": {"buttonsResponseMessage": {"selectedButtonId": "yes"}},
        }
        self.assertEqual(Message.from_raw(raw).text, "yes")
        raw["message"] = {"listResponseMessage": {"selectedRowId": "row_1", "title": "Row"}}
        self.assertEqual(Message.from_raw(raw).text, "row_1")


if __name__ == "__main__":
    unittest.main()
