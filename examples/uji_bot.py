"""Uji Stareys: jalankan dari folder project setelah `pip install .`.

Pertama kali : .venv/bin/python examples/uji_bot.py 628xxxxxxxxxx
Selanjutnya  : .venv/bin/python examples/uji_bot.py
Lalu kirim "ping" ke nomor bot dari HP lain.
"""
import asyncio
import sys

from stareys import Client, Events


async def main():
    client = Client("session")

    @client.on(Events.CONNECTED)
    async def on_connected(event):
        print("[OK] Tersambung. Kirim 'ping' dari HP lain.")

    @client.on(Events.MESSAGE)
    async def on_message(event):
        print("[PESAN]", event.key.remote_jid, event.text)
        if event.text == "ping":
            await client.reply(event, "pong")
            print("[OK] pong terkirim")

    await client.start()
    try:
        if len(sys.argv) > 1:
            code = await client.request_pairing_code(sys.argv[1])
            print("Kode tautan:", code)
        await asyncio.Event().wait()
    finally:
        await client.stop()


try:
    asyncio.run(main())
except KeyboardInterrupt:
    print("\nBerhenti.")
