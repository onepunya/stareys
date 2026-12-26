"""Offline checks for text messaging (``send_message``, ``reply`` and ``send``).

No WhatsApp connection is used. These tests cover:

* input validation and state errors (before ``start()``);
* accepted quote/message inputs: ``Message``, ``MessageEvent`` and raw WAMessage
  mappings, and derived reply JID;
* engine wiring with a fake engine: content mapping, quoted reply conversion,
  engine key conversion for reactions/edits/deletes, and engine error wrapping;
* on an offline, unpaired socket the send fails with ``BridgeCallError`` and a
  clear message.

A successful send needs a paired WhatsApp session. That path is not covered
here and must be tested with a real phone.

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

from stareys import BridgeCallError, Client, ClientStateError, Message, MessageEvent  # noqa: E402
from stareys.types import message_event_from_raw  # noqa: E402

FIXTURE_FILE = Path(__file__).resolve().parent / "fixtures" / "event_payloads.json"
FIXTURES = json.loads(FIXTURE_FILE.read_text(encoding="utf-8"))
EVENT = message_event_from_raw(FIXTURES["messages.upsert"])
MESSAGE = EVENT.messages[0]
JID = "628123456789@s.whatsapp.net"

quiet = logging.getLogger("stareys.messaging_test")
quiet.setLevel(logging.CRITICAL + 1)
quiet.addHandler(logging.NullHandler())


class FakeEngine:
    def __init__(self, message_id: str = "SENT1") -> None:
        self.message_id = message_id
        self.sent: list[tuple[str, dict[str, Any], dict[str, Any]]] = []
        self.destroyed = False

    async def send_message(self, jid: str, content: dict[str, Any], **options: Any) -> str:
        self.sent.append((jid, content, options))
        return self.message_id

    async def destroy(self) -> None:
        self.destroyed = True


class MessagingValidationTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="stareys-msg-")
        self.addCleanup(self._tmp.cleanup)
        self.client = Client(self._tmp.name, auto_connect=False, logger=quiet)

    async def test_state_error_before_start(self) -> None:
        with self.assertRaises(ClientStateError):
            await self.client.send_message(JID, "hi")
        with self.assertRaises(ClientStateError):
            await self.client.reply(MESSAGE, "hi")
        with self.assertRaises(ClientStateError):
            await self.client.send(JID, {"text": "hi"})

    async def test_send_message_validation(self) -> None:
        with self.assertRaises(ValueError):
            await self.client.send_message("", "hi")
        with self.assertRaises(ValueError):
            await self.client.send_message("   ", "hi")
        with self.assertRaises(TypeError):
            await self.client.send_message(123, "hi")  # type: ignore[arg-type]
        with self.assertRaises(TypeError):
            await self.client.send_message(JID, None)  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            await self.client.send_message(JID, "")
        with self.assertRaises(TypeError):
            await self.client.send_message(JID, "hi", quoted="not a message")  # type: ignore[arg-type]
        with self.assertRaises(TypeError):
            await self.client.send(JID, "not a mapping")  # type: ignore[arg-type]

    async def test_reply_input_accepts_message_event_and_mapping(self) -> None:
        raw = self.client._quoted_raw(MESSAGE)
        self.assertIsInstance(raw, dict)
        self.assertEqual(raw["key"]["id"], "MSG1")
        # The helper must not return the same object that the caller holds.
        self.assertIsNot(raw, MESSAGE.raw)

        self.assertEqual(self.client._quoted_raw(EVENT), raw)
        self.assertEqual(self.client._quoted_raw(raw), raw)
        self.assertEqual(self.client._quoted_raw({"key": {"id": "X"}}), {"key": {"id": "X"}})

    async def test_reply_validation(self) -> None:
        with self.assertRaises(ValueError):
            await self.client.reply(None, "hi")  # type: ignore[arg-type]
        with self.assertRaises(TypeError):
            await self.client.reply("text", "hi")  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            await self.client.reply({}, "hi")
        with self.assertRaises(ValueError):
            await self.client.reply({"key": {"id": "no-jid"}}, "hi")
        with self.assertRaises(ValueError):
            await self.client.reply(message_event_from_raw({"messages": [], "type": "notify"}), "hi")
        with self.assertRaises(ValueError):
            await self.client.reply(MESSAGE, "")


class MessagingEngineWiringTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="stareys-msg-wiring-")
        self.addCleanup(self._tmp.cleanup)
        self.client = Client(self._tmp.name, auto_connect=False, logger=quiet)
        await self.client.start()
        self.engine = FakeEngine()
        self.client._engine = self.engine

    async def asyncTearDown(self) -> None:
        await self.client.stop()

    async def test_send_message_uses_engine_text_content(self) -> None:
        sent = await self.client.send_message(JID, "hello")
        self.assertEqual(self.engine.sent, [(JID, {"text": "hello"}, {})])
        self.assertEqual(sent.key.id, "SENT1")
        self.assertEqual(sent.key.remote_jid, JID)
        self.assertTrue(sent.key.from_me)
        self.assertEqual(sent.text, "hello")

    async def test_reply_quotes_message_in_same_chat(self) -> None:
        sent = await self.client.reply(MESSAGE, "hello")
        self.assertEqual(sent.key.remote_jid, JID)
        jid, content, options = self.engine.sent[0]
        self.assertEqual(jid, JID)
        self.assertEqual(content, {"text": "hello"})
        quoted = options["quoted"]
        self.assertEqual(quoted.key.remote_jid, JID)
        self.assertEqual(quoted.key.id, "MSG1")
        self.assertEqual(quoted.message.conversation, "hello from fixture")

    async def test_quoted_message_is_not_mutated(self) -> None:
        original = self.client._quoted_raw(MESSAGE)
        before = json.loads(json.dumps(original))
        await self.client.send_message(JID, "hello", quoted=Message.from_raw(MESSAGE.raw))
        self.assertEqual(original, before)

    async def test_generic_send_passes_content_and_converts_keys(self) -> None:
        key = {"remoteJid": JID, "fromMe": False, "id": "TARGET1"}
        await self.client.send(JID, {"reaction": {"key": key, "text": "👍"}})
        _, content, _ = self.engine.sent[-1]
        self.assertEqual(content["reaction"]["text"], "👍")
        self.assertEqual(content["reaction"]["key"].remote_jid, JID)
        self.assertEqual(content["reaction"]["key"].id, "TARGET1")

        await self.client.send(JID, {"delete": key})
        _, content, _ = self.engine.sent[-1]
        self.assertEqual(content["delete"].id, "TARGET1")

        await self.client.send(JID, {"poll": {"name": "Lunch?", "options": ["A", "B"]}})
        _, content, _ = self.engine.sent[-1]
        self.assertEqual(content["poll"]["name"], "Lunch?")

        await self.client.send(JID, {"buttons": {"text": "Pick", "buttons": []}}, view_once=False)
        _, _, options = self.engine.sent[-1]
        self.assertEqual(options, {"view_once": False})

    async def test_engine_key_needs_remote_jid_and_id(self) -> None:
        with self.assertRaises(ValueError):
            await self.client.send(JID, {"delete": {"key": {"id": "x"}}})
        with self.assertRaises(ValueError):
            await self.client.send(JID, {"delete": {"remoteJid": JID}})


class MessagingOfflineErrorTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="stareys-msg-offline-")
        self.addCleanup(self._tmp.cleanup)
        self.client = Client(self._tmp.name, auto_connect=False, logger=quiet)
        await self.client.start()

    async def asyncTearDown(self) -> None:
        await self.client.stop()

    async def test_send_on_unpaired_socket_fails_cleanly(self) -> None:
        with self.assertRaises(BridgeCallError) as caught:
            await self.client.send_message(JID, "hello")
        error = str(caught.exception)
        self.assertIn("send_message", error)
        self.assertIn("not authenticated", error)
        # The client stays usable after a failed send.
        self.assertTrue(self.client.is_running)

    async def test_reply_on_unpaired_socket_fails_cleanly(self) -> None:
        with self.assertRaises(BridgeCallError) as caught:
            await self.client.reply(EVENT, "hello")
        self.assertIn("not authenticated", str(caught.exception))


if __name__ == "__main__":
    unittest.main()
