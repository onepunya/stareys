"""Live connection demo: real WhatsApp network, QR event, pairing code.

Needs network access to WhatsApp. Uses a temporary session directory, prints
only lengths and status, and never prints a QR string, a pairing code, or
credentials. Nothing is paired.

Run from the repository root:

    python examples/connection_live.py
"""

from __future__ import annotations

import asyncio
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from stareys import Client, Events  # noqa: E402


async def main() -> None:
    with tempfile.TemporaryDirectory(prefix="stareys-live-") as tmp:
        client = Client(tmp)
        seen = {"qr": False, "connected": False}

        @client.on(Events.QR_CODE)
        async def on_qr(event):
            seen["qr"] = True
            print("QR string received, length:", len(event.qr))

        @client.on(Events.CONNECTED)
        async def on_connected(event):
            seen["connected"] = True
            print("connected (already linked session)")

        @client.on(Events.DISCONNECTED)
        async def on_disconnected(event):
            print("disconnected")

        await client.start()
        for _ in range(30):
            if seen["qr"] or seen["connected"]:
                break
            await asyncio.sleep(1.0)
        print("qr received:", seen["qr"], "connected:", seen["connected"])
        await client.stop()


if __name__ == "__main__":
    asyncio.run(main())
