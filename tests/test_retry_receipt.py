"""Offline checks for retry receipts and sender-key-only payloads."""

from __future__ import annotations

import asyncio
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from stareys._engine import WhatsAppClient  # noqa: E402
from stareys._engine.proto import WAProto_pb2 as proto  # noqa: E402
from stareys._engine.wabinary.types import BinaryNode  # noqa: E402

GROUP = "123@g.us"
SENDER = "628111@s.whatsapp.net"


def stanza(*kinds: str) -> BinaryNode:
    return BinaryNode(
        tag="message",
        attrs={"id": "ABC", "from": GROUP, "participant": SENDER, "t": "1700000000"},
        content=[BinaryNode(tag="enc", attrs={"type": k}, content=k.encode()) for k in kinds],
    )


class RetryReceiptTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.client, _ = await WhatsAppClient.from_auth_folder(self.tmp.name)
        self.sent: list[BinaryNode] = []
        self.upserts: list = []

        async def send_node(node):
            self.sent.append(node)

        self.client.socket.send_node = send_node
        self.client.socket.events.on("messages.upsert", self.upserts.append)

    async def asyncTearDown(self) -> None:
        if self.client._message_worker:
            self.client._message_worker.cancel()
        self.tmp.cleanup()

    async def process(self, node: BinaryNode) -> list[BinaryNode]:
        self.sent.clear()
        await self.client._schedule_message_stanza(node)
        await asyncio.wait_for(self.client._message_queue.join(), 5)
        return [n for n in self.sent if n.tag == "receipt"]

    async def test_decrypt_failure_asks_for_resend_then_sends_keys(self) -> None:
        async def fail(*args, **kwargs):
            raise ValueError("no session")

        self.client.signal.decrypt_message = fail
        first = await self.process(stanza("msg"))
        self.assertEqual([r.attrs.get("type") for r in first], ["retry"])
        self.assertEqual([c.tag for c in first[0].content], ["retry", "registration"])
        second = await self.process(stanza("msg"))
        self.assertEqual(second[0].content[0].attrs["count"], "2")
        self.assertEqual(second[0].content[-1].tag, "keys")
        for _ in range(3):
            await self.process(stanza("msg"))
        self.assertEqual(await self.process(stanza("msg")), [])

    async def test_key_hand_off_does_not_hide_the_real_message(self) -> None:
        hand_off = proto.Message()
        hand_off.senderKeyDistributionMessage.groupId = GROUP
        hand_off.senderKeyDistributionMessage.axolotlSenderKeyDistributionMessage = b"x"
        text = proto.Message(conversation=".menu")

        def padded(message):
            return message.SerializeToString() + b"\x01"

        async def pairwise(*args, **kwargs):
            return padded(hand_off)

        async def group(*args, **kwargs):
            return padded(text)

        async def process_key(*args, **kwargs):
            return None

        self.client.signal.decrypt_message = pairwise
        self.client.signal.decrypt_group_message = group
        self.client.signal.process_sender_key_distribution_message = process_key
        receipts = await self.process(stanza("pkmsg", "skmsg"))
        self.assertEqual([m.message.conversation for u in self.upserts for m in u.messages], [".menu"])
        self.assertEqual([r.attrs.get("type") for r in receipts], [None])


if __name__ == "__main__":
    unittest.main()
