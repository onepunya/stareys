"""Bot dadakan untuk mengetes Stareys. Kirim .menu dari nomor lain.

.venv/bin/python bot_tes.py 628xxxx   (pertama kali)
.venv/bin/python bot_tes.py           (setelah tertaut)
"""
import asyncio
import base64
import sys
import traceback

from stareys import Client, ClientStateError, Events

PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR4nGP4z8DwHwAFAAH/iZk9HQAAAABJRU5ErkJggg=="
)
MENU = ".ping .reply .react .edit .hapus .gambar .dokumen .tombol .poll\nKirim foto dengan caption .unduh"

client = Client("session")
siap = asyncio.Event()


tugas = set()


@client.on(Events.QR_CODE)
async def on_qr(event):
    siap.set()


async def jalankan(msg):
    jid, cmd = msg.key.remote_jid, (msg.text or "").strip().lower()
    if cmd == ".menu":
        await client.send_message(jid, MENU)
    elif cmd == ".ping":
        await client.send_message(jid, "pong")
    elif cmd == ".reply":
        await client.reply(msg, "ini balasan")
    elif cmd == ".react":
        await client.react(msg, "👍")
    elif cmd in (".edit", ".hapus"):
        sent = await client.send_message(jid, "tunggu 3 detik...")
        await asyncio.sleep(3)
        if cmd == ".edit":
            await client.edit_message(sent, "sudah diedit")
        else:
            await client.delete_message(sent)
    elif cmd == ".gambar":
        await client.send_image(jid, PNG, caption="tes gambar", mimetype="image/png")
    elif cmd == ".dokumen":
        await client.send_document(jid, b"halo", filename="tes.txt", mimetype="text/plain")
    elif cmd == ".tombol":
        await client.send_buttons(jid, "Pilih", [{"id": ".ping", "text": "Ping"}])
    elif cmd == ".poll":
        await client.send(jid, {"poll": {"name": "Makan?", "options": ["Nasi", "Mie"]}})
    elif cmd == ".unduh":
        data = await client.download_media(msg)
        await client.reply(msg, f"terunduh {len(data)} byte")
    else:
        return
    print("[OK]", cmd)


@client.on(Events.MESSAGE)
async def on_message(event):
    if event.upsert_type != "notify":
        return
    for msg in event.messages:
        if msg.key.from_me:
            continue
        print("[MASUK]", msg.key.remote_jid, msg.text)
        t = asyncio.create_task(aman(msg))
        tugas.add(t)
        t.add_done_callback(tugas.discard)


async def aman(msg):
    try:
        await jalankan(msg)
    except Exception:
        print("[GAGAL]", msg.text)
        traceback.print_exc()


@client.on(Events.CONNECTED)
async def on_connected(event):
    print("[OK] tersambung")
    siap.set()


@client.on(Events.DISCONNECTED)
async def on_disconnected(event):
    print("[PUTUS]")


async def main():
    await client.start()
    try:
        if len(sys.argv) > 1:
            await asyncio.wait_for(siap.wait(), 60)
            try:
                print("Kode tautan:", await client.request_pairing_code(sys.argv[1]))
            except ClientStateError:
                print("Sudah tertaut, tidak perlu kode.")
        await asyncio.Event().wait()
    finally:
        await client.stop()


try:
    asyncio.run(main())
except KeyboardInterrupt:
    print("\nBerhenti.")
