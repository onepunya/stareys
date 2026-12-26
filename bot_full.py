"""Bot dadakan untuk mengetes Stareys. Kirim .menu dari nomor lain.

.venv/bin/python bot_tes.py 628xxxx   (pertama kali)
.venv/bin/python bot_tes.py           (setelah tertaut)
"""
import asyncio
import base64
import collections
import io
import json
import sys
import wave
import traceback

from stareys import Client, ClientStateError, Events

PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR4nGP4z8DwHwAFAAH/iZk9HQAAAABJRU5ErkJggg=="
)
MENU = ".tes (semua sekaligus)  .event\n.ping .reply .react .edit .hapus .gambar .dokumen .tombol .poll\nKirim foto dengan caption .unduh"

client = Client("session")
siap = asyncio.Event()


tugas = set()


@client.on(Events.QR_CODE)
async def on_qr(event):
    siap.set()


WEBP = base64.b64decode("UklGRhoAAABXRUJQVlA4TA0AAAAvAAAAEAcQERGIiP4HAA==")
kejadian = collections.Counter()


@client.on_raw()
async def catat_event(raw):
    kejadian[raw.name] += 1


def bunyi():
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(8000)
        w.writeframes(bytes(16000))
    return buf.getvalue()


async def tes_semua(msg):
    jid = msg.key.remote_jid
    kirim = {}

    async def teks():
        kirim["teks"] = await client.send_message(jid, "tes teks")

    async def gambar():
        kirim["gambar"] = await client.send_image(jid, PNG, caption="tes gambar", mimetype="image/png")

    daftar = [
        ("kirim teks", teks),
        ("reply", lambda: client.reply(msg, "tes reply")),
        ("react", lambda: client.react(msg, "👍")),
        ("edit", lambda: client.edit_message(kirim["teks"], "teks ini sudah diedit")),
        ("kirim lalu hapus", None),
        ("typing", lambda: client.send_typing(jid, True)),
        ("tandai dibaca", lambda: client.mark_read(msg)),
        ("gambar", gambar),
        ("dokumen", lambda: client.send_document(jid, b"halo", filename="tes.txt", mimetype="text/plain")),
        ("audio", lambda: client.send_audio(jid, bunyi(), mimetype="audio/wav")),
        ("stiker", lambda: client.send_sticker(jid, WEBP, mimetype="image/webp")),
        ("tombol", lambda: client.send_buttons(jid, "Pencet tombolnya", [{"id": ".ping", "text": "Ping"}])),
        ("poll", lambda: client.send(jid, {"poll": {"name": "Makan?", "options": ["Nasi", "Mie"]}})),
        ("rich html", lambda: client.send_rich_html(jid, "<h1>Halo</h1>", title="Tes")),
    ]
    if jid.endswith("@g.us"):
        daftar.append(("daftar grup", lambda: client.engine.fetch_all_groups()))

    async def hapus():
        sent = await client.send_message(jid, "pesan ini harus terhapus")
        await asyncio.sleep(2)
        await client.delete_message(sent)

    hasil = []
    for nama, aksi in daftar:
        try:
            await asyncio.wait_for((aksi or hapus)(), 45)
            hasil.append(f"✅ {nama}")
        except Exception as e:
            hasil.append(f"❌ {nama}: {type(e).__name__}: {e}"[:200])
            print("[GAGAL]", nama)
            traceback.print_exc()
        await asyncio.sleep(2)
    laporan = "\n".join(hasil)
    print(laporan)
    await client.send_message(jid, laporan + "\n\n✅ = terkirim tanpa error, tetap cek tampilannya.")


async def jalankan(msg):
    jid, cmd = msg.key.remote_jid, (msg.text or "").strip().lower()
    if cmd == ".tes":
        await tes_semua(msg)
    elif cmd == ".event":
        isi = "\n".join(f"{n}: {j}" for n, j in sorted(kejadian.items()))
        await client.send_message(jid, isi or "belum ada event")
    elif cmd == ".menu":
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
        print("[MASUK]", msg.key.remote_jid, repr(msg.text), list(msg.message))
        if any("Response" in k or "Reply" in k for k in msg.message):
            print("[TOMBOL]", json.dumps(msg.message, default=str)[:1500])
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
