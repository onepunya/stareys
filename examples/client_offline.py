"""Offline demo of the public Stareys API.

Creates a client with ``auto_connect=False``, prints lifecycle info, and feeds
one synthetic engine event through the same path as a real network event. No
network connection is made.

Run from the repository root:

    python examples/client_offline.py
"""

from __future__ import annotations

import asyncio
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from stareys import Client, Events, RawEvent  # noqa: E402
from stareys._engine import ConnectionUpdate  # noqa: E402


async def main() -> None:
    with tempfile.TemporaryDirectory(prefix="stareys-example-") as tmp:
        client = Client(tmp, auto_connect=False)

        @client.on(Events.CONNECTION_UPDATE)
        async def on_update(event):
            print("connection:", event.connection)

        @client.on(Events.CONNECTED)
        async def on_connected(event):
            print("connected flag:", client.is_connected)

        @client.on_raw()
        async def on_raw(event: RawEvent):
            print("raw:", event.name)

        await client.start()
        print("engine:", client.info)
        await client._handle_engine_event(
            "connection.update", ConnectionUpdate(connection="open")
        )
        await asyncio.sleep(0.1)
        await client.stop()
        print("stopped:", not client.is_running)


if __name__ == "__main__":
    asyncio.run(main())
