"""Event parity tests for the Stareys event model.

Every mapped upstream event has a synthetic payload fixture in
``tests/fixtures/event_payloads.json``. Each fixture goes through the same
conversion path as a real engine event: ``Client._handle_engine_event`` ->
converter -> asyncio queue -> dispatcher -> typed handler and raw handler.

The tests check:

* every mapped upstream event reaches its Stareys event id(s) with the expected
  Python type;
* the full payload is kept (``.raw``, ``to_dict()``, raw handler), and
  conversion never drops a field;
* unknown upstream events still go to ``Events.UNKNOWN`` (raw fallback);
* credentials updates expose field names only, never secret values.

The fixtures are shaped like the Baileys 7.3.1 TypeScript event map. The engine
emits Baileys-style event names and the converter maps engine objects to these
shapes, so these are parity tests for the Stareys side of the boundary.
"""

from __future__ import annotations

import asyncio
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

from stareys import (  # noqa: E402
    Chat,
    Client,
    ConnectionUpdate,
    Contact,
    CredentialsUpdate,
    Event,
    Events,
    Group,
    MessageEvent,
    PresenceUpdate,
    RawEvent,
    Receipt,
)
from stareys.events import (  # noqa: E402
    ALL_EVENTS,
    DERIVED_EVENTS,
    EVENT_SOURCES,
    UPSTREAM_TO_EVENT,
    events_for_upstream,
)

FIXTURE_FILE = Path(__file__).resolve().parent / "fixtures" / "event_payloads.json"
FIXTURES: dict[str, Any] = json.loads(FIXTURE_FILE.read_text(encoding="utf-8"))

quiet = logging.getLogger("stareys.parity_test")
quiet.setLevel(logging.CRITICAL + 1)
quiet.addHandler(logging.NullHandler())


class MappingInvariantTests(unittest.TestCase):
    """Static checks between the mapping, the audit inventory and the fixtures."""

    def test_every_mapped_event_has_a_fixture(self) -> None:
        missing = sorted(set(UPSTREAM_TO_EVENT) - set(FIXTURES))
        self.assertEqual(missing, [], "mapped upstream events without a fixture")
        extra = sorted(set(FIXTURES) - set(UPSTREAM_TO_EVENT))
        self.assertEqual(extra, [], "fixtures without a mapped upstream event")

    def test_mapping_is_consistent(self) -> None:
        self.assertEqual(set(EVENT_SOURCES), set(ALL_EVENTS))
        for event_id, sources in EVENT_SOURCES.items():
            if event_id in DERIVED_EVENTS:
                continue
            self.assertEqual(len(sources), 1, event_id)
            self.assertIn(event_id, events_for_upstream(sources[0]))
        self.assertEqual(
            set(UPSTREAM_TO_EVENT),
            {sources[0] for event_id, sources in EVENT_SOURCES.items() if event_id not in DERIVED_EVENTS},
        )

    def test_audit_inventory_matches_mapping(self) -> None:
        inventory = json.loads((ROOT / "docs" / "event_inventory.json").read_text(encoding="utf-8"))
        mapped = {e["upstream_event"] for e in inventory["events"] if e["mapped"]}
        self.assertEqual(mapped, set(UPSTREAM_TO_EVENT))
        self.assertEqual(
            {e["upstream_event"] for e in inventory["events"] if e["mapped"] and not e["has_fixture"]},
            set(),
        )


class EventParityTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="stareys-parity-")
        self.addCleanup(self._tmp.cleanup)
        self.client = Client(self._tmp.name, auto_connect=False, logger=quiet)
        self.received: dict[str, list[Any]] = {event_id: [] for event_id in ALL_EVENTS}
        self.received[Events.UNKNOWN] = []
        self.raw_by_name: dict[str, list[RawEvent]] = {}

        for event_id in ALL_EVENTS:

            @self.client.on(event_id)
            async def handler(value: Any, _event_id: str = event_id) -> None:
                self.received[_event_id].append(value)

        @self.client.on(Events.UNKNOWN)
        async def on_unknown(value: RawEvent) -> None:
            self.received[Events.UNKNOWN].append(value)

        @self.client.on_raw()
        async def on_raw(value: RawEvent) -> None:
            self.raw_by_name.setdefault(value.name, []).append(value)

        await self.client.start()

    async def asyncTearDown(self) -> None:
        await self.client.stop()

    async def _emit(self, name: str, payload: Any) -> None:
        await self.client._handle_engine_event(name, payload)

    async def _wait(self, predicate, what: str, timeout: float = 5.0) -> None:
        loop = asyncio.get_running_loop()
        deadline = loop.time() + timeout
        while not predicate():
            if loop.time() >= deadline:
                raise AssertionError(f"timeout waiting for {what}")
            await asyncio.sleep(0.01)

    def _matches(self, event_id: str, value: Any, fixture: Any) -> bool:
        if event_id == Events.CREDS_UPDATE:
            return (
                isinstance(value, CredentialsUpdate)
                and value.changed_fields == tuple(sorted(fixture))
            )
        if event_id == Events.MESSAGE:
            return isinstance(value, MessageEvent) and value.raw == fixture
        if event_id in (Events.CONNECTION_UPDATE, Events.CONNECTED, Events.DISCONNECTED):
            return (
                isinstance(value, ConnectionUpdate)
                and value.event == event_id
                and value.raw == fixture
            )
        if event_id in (Events.CHATS_UPSERT, Events.CHATS_UPDATE):
            return isinstance(value, tuple) and all(isinstance(x, Chat) for x in value)
        if event_id in (Events.CONTACTS_UPSERT, Events.CONTACTS_UPDATE):
            return isinstance(value, tuple) and all(isinstance(x, Contact) for x in value)
        if event_id in (Events.GROUPS_UPSERT, Events.GROUPS_UPDATE):
            return isinstance(value, tuple) and all(isinstance(x, Group) for x in value)
        if event_id == Events.MESSAGE_RECEIPT_UPDATE:
            return isinstance(value, tuple) and all(isinstance(x, Receipt) for x in value)
        if event_id == Events.PRESENCE_UPDATE:
            return isinstance(value, PresenceUpdate) and value.raw == fixture
        if event_id == Events.UNKNOWN:
            return isinstance(value, RawEvent)
        return isinstance(value, Event) and value.payload == fixture

    def _expected_event_ids(self, upstream: str, fixture: Any) -> list[str]:
        expected: list[str] = []
        for event_id in events_for_upstream(upstream):
            if event_id == Events.QR_CODE:
                if isinstance(fixture, dict) and fixture.get("qr"):
                    expected.append(event_id)
            elif event_id == Events.DISCONNECTED:
                if isinstance(fixture, dict) and fixture.get("connection") == "close":
                    expected.append(event_id)
            elif event_id == Events.CONNECTED:
                if isinstance(fixture, dict) and fixture.get("connection") == "open":
                    expected.append(event_id)
            else:
                expected.append(event_id)
        return expected

    async def test_every_mapped_event_payload(self) -> None:
        self.assertEqual(set(FIXTURES), set(UPSTREAM_TO_EVENT), "fixture/mapping mismatch")

        for upstream in sorted(FIXTURES):
            fixture = FIXTURES[upstream]
            expected_ids = self._expected_event_ids(upstream, fixture)
            self.assertTrue(expected_ids, upstream)

            await self._emit(upstream, fixture)

            def arrived(name: str = upstream, ids: list[str] = expected_ids, data: Any = fixture) -> bool:
                raws = self.raw_by_name.get(name, ())
                if not any(raw.data == data for raw in raws):
                    return False
                for event_id in ids:
                    if not any(self._matches(event_id, value, data) for value in self.received[event_id]):
                        return False
                return True

            await self._wait(arrived, f"parity events for {upstream}")

            # Raw handler keeps the complete payload and the original JSON text.
            raw = next(r for r in self.raw_by_name[upstream] if r.data == fixture)
            self.assertEqual(json.loads(raw.raw), fixture, upstream)

            primary = UPSTREAM_TO_EVENT[upstream]
            self.assertIn(primary, expected_ids, upstream)
            value = next(v for v in self.received[primary] if self._matches(primary, v, fixture))
            self.assertIsNotNone(value)

            if primary == Events.CREDS_UPDATE:
                self.assertEqual(value.changed_fields, ("account", "me"))
                self.assertEqual(
                    value.to_dict(),
                    {"event": Events.CREDS_UPDATE, "changed_fields": ["account", "me"]},
                )
                self.assertNotIn("Tester", repr(value))
                self.assertNotIn("fixture", str(value.to_dict()))
            elif isinstance(value, Event):
                self.assertEqual(value.to_dict(), {"event": primary, "payload": fixture}, upstream)
            elif hasattr(value, "raw") and isinstance(value.raw, (dict, list)):
                self.assertEqual(value.raw, fixture, upstream)
                self.assertEqual(json.loads(json.dumps(value.to_dict())), fixture, upstream)

            self.assertEqual(self.client.unmapped_events, {}, upstream)

        self.assertEqual(self.received[Events.UNKNOWN], [])

    async def test_typed_payload_fields(self) -> None:
        for upstream in sorted(FIXTURES):
            await self._emit(upstream, FIXTURES[upstream])

        await self._wait(lambda: len(self.raw_by_name) >= len(FIXTURES), "all raw events")

        message = next(v for v in self.received[Events.MESSAGE] if isinstance(v, MessageEvent))
        self.assertEqual(message.text, "hello from fixture")
        self.assertEqual(message.upsert_type, "notify")
        self.assertEqual(message.request_id, "REQ1")
        self.assertEqual(message.key.remote_jid, "628123456789@s.whatsapp.net")
        self.assertEqual(message.messages[0].push_name, "Tester")
        self.assertEqual(message.messages[0].timestamp, 1700000000)
        self.assertEqual(message.messages[0].to_dict(), FIXTURES["messages.upsert"]["messages"][0])

        chat = next(v for v in self.received[Events.CHATS_UPSERT] if isinstance(v, tuple))[0]
        self.assertEqual(chat.name, "Tester")
        self.assertEqual(chat.unread_count, 2)
        self.assertIs(chat.archived, False)
        self.assertEqual(chat.to_dict(), FIXTURES["chats.upsert"][0])

        updated_chat = next(v for v in self.received[Events.CHATS_UPDATE] if isinstance(v, tuple))[0]
        self.assertEqual(updated_chat.unread_count, 3)
        self.assertIs(updated_chat.archived, True)

        contact = next(v for v in self.received[Events.CONTACTS_UPSERT] if isinstance(v, tuple))[0]
        self.assertEqual(contact.name, "Tester")
        self.assertEqual(contact.lid, "12345@lid")
        self.assertEqual(contact.phone_number, "628123456789")
        self.assertEqual(contact.username, "tester")

        group = next(v for v in self.received[Events.GROUPS_UPSERT] if isinstance(v, tuple))[0]
        self.assertEqual(group.subject, "Demo Group")
        self.assertEqual(group.participants[0].id, "628555@s.whatsapp.net")
        self.assertEqual(group.participants[0].role, "superadmin")
        self.assertEqual(group.to_dict(), FIXTURES["groups.upsert"][0])

        receipt = next(v for v in self.received[Events.MESSAGE_RECEIPT_UPDATE] if isinstance(v, tuple))[0]
        self.assertEqual(receipt.key.id, "MSG1")
        self.assertEqual(receipt.user_jid, "628123456789@s.whatsapp.net")
        self.assertEqual(receipt.receipt_timestamp, 1700000002)
        self.assertEqual(receipt.read_timestamp, 1700000003)

        presence = next(v for v in self.received[Events.PRESENCE_UPDATE] if isinstance(v, PresenceUpdate))
        self.assertEqual(presence.chat_id, "628123456789@s.whatsapp.net")
        self.assertEqual(
            presence.presences["628123456789@s.whatsapp.net"]["lastKnownPresence"], "composing"
        )

        connection = next(
            v
            for v in self.received[Events.CONNECTION_UPDATE]
            if isinstance(v, ConnectionUpdate) and v.connection == "open"
        )
        self.assertIs(connection.is_new_login, True)
        self.assertIs(connection.is_online, True)
        self.assertIs(connection.received_pending_notifications, True)

        connected = next(
            v
            for v in self.received[Events.CONNECTED]
            if isinstance(v, ConnectionUpdate) and v.event == Events.CONNECTED
        )
        self.assertEqual(connected.connection, "open")
        self.assertEqual(connected.raw, FIXTURES["connection.update"])

        call = next(
            v for v in self.received[Events.CALL] if isinstance(v, Event) and v.payload == FIXTURES["call"]
        )
        self.assertEqual(call.event, Events.CALL)
        self.assertEqual(call.payload[0]["id"], "CALL1")
        self.assertEqual(call.to_dict(), {"event": Events.CALL, "payload": FIXTURES["call"]})

    async def test_unknown_event_fallback(self) -> None:
        payload = {"anything": [1, 2, 3]}
        await self._emit("stareys.unmapped.fixture", payload)
        await self._wait(lambda: len(self.received[Events.UNKNOWN]) == 1, "unknown fallback")
        event = self.received[Events.UNKNOWN][0]
        self.assertIsInstance(event, RawEvent)
        self.assertEqual(event.name, "stareys.unmapped.fixture")
        self.assertEqual(event.data, payload)
        self.assertEqual(self.client.unmapped_events, {"stareys.unmapped.fixture": 1})


if __name__ == "__main__":
    unittest.main()
