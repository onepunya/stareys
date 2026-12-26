# Stareys

**Async WhatsApp library for Python, with a Baileys-style event flow. No Node.js.**

![Python](https://img.shields.io/badge/python-3.11%2B-blue)
![License](https://img.shields.io/badge/license-MIT-green)
![Status](https://img.shields.io/badge/status-pre--alpha-orange)

Stareys speaks the WhatsApp Web Multi-Device protocol in a single Python process. It runs on a bundled copy of [PyLeys](https://github.com/Elang-elang/PyLeys), which is inspired by [Baileys](https://github.com/WhiskeySockets/Baileys).

> **Unofficial.** Stareys is not affiliated with WhatsApp or Meta. Using unofficial clients may violate WhatsApp's Terms of Service and can get a number banned. Do not use it for spam.

## Features

- QR and pairing-code login, with saved sessions and auto-reconnect
- Typed events, plus raw Baileys-shaped events
- Text, image, video, audio, document and sticker messages
- Reply, react, edit, delete, mark as read, typing indicator
- Buttons, rich HTML, polls, media download

## Install

```bash
pip install stareys
```

On Termux (not tested yet):

```bash
pkg install python python-cryptography
python -m venv --system-site-packages .venv
source .venv/bin/activate
pip install stareys
```

`ffmpeg` is optional and improves outgoing media handling.

## Quick start

Save as `bot.py`:

```python
import asyncio
import sys

from stareys import Client, Events

client = Client("session")          # 1. session folder
ready = asyncio.Event()


@client.on(Events.QR_CODE)          # 2. login
async def on_qr(event):
    ready.set()


@client.on(Events.CONNECTED)        # 3. connection
async def on_connected(event):
    ready.set()
    print("connected")


@client.on(Events.MESSAGE)          # 4. messages (messages.upsert)
async def on_message(event):
    if event.upsert_type != "notify":
        return
    for msg in event.messages:
        if msg.key.from_me:
            continue
        if msg.text == ".ping":
            await client.reply(msg, "pong")


async def main():
    await client.start()
    try:
        if len(sys.argv) > 1:       # first login only: python bot.py 628xxx
            await asyncio.wait_for(ready.wait(), 60)
            if not client.is_connected:
                print("Pairing code:", await client.request_pairing_code(sys.argv[1]))
        await asyncio.Event().wait()
    finally:
        await client.stop()


asyncio.run(main())
```

```bash
python bot.py 628123456789   # first time: enter the code under Linked devices
python bot.py                # afterwards: the saved session is used
```

For QR login, render `event.qr` with any QR library.

## Coming from Baileys

| Baileys | Stareys |
|---|---|
| `useMultiFileAuthState("session")` + `makeWASocket()` | `Client("session")` |
| `sock.ev.on("connection.update")` | `@client.on(Events.CONNECTION_UPDATE)` |
| `sock.ev.on("messages.upsert")` | `@client.on(Events.MESSAGE)` |
| `sock.requestPairingCode(num)` | `client.request_pairing_code(num)` |
| `sock.sendMessage(jid, { text })` | `client.send_message(jid, text)` |
| `sock.sendMessage(jid, content)` | `client.send(jid, content)` |

Credentials are saved for you, and reconnecting is on by default (`reconnect=True`).

## Sending

```python
sent = await client.send_message(jid, "hello")
await client.edit_message(sent, "hello again")
await client.delete_message(sent)

await client.react(msg, "👍")
await client.mark_read(msg)
await client.send_typing(jid, True)

await client.send_image(jid, "photo.jpg", caption="look")
await client.send_video(jid, "clip.mp4")
await client.send_audio(jid, "voice.ogg")
await client.send_document(jid, "report.pdf")
await client.send_sticker(jid, "sticker.webp")

await client.send_buttons(jid, "Choose", [{"id": ".ping", "text": "Ping"}])
await client.send_rich_html(jid, "<h1>Hello</h1>", title="Card")
await client.send(jid, {"poll": {"name": "Lunch?", "options": ["Rice", "Noodles"]}})

data = await client.download_media(msg)
```

Anything not wrapped yet (groups, newsletters, business) is reachable through `client.engine` after `start()`.

## Documentation

- `docs/client.md`: client reference
- `docs/events.md`: event reference
- `examples/`: runnable examples

## Community

Questions and ideas: [Discussions](https://github.com/onepunya/stareys/discussions). Bugs: [Issues](https://github.com/onepunya/stareys/issues).

## Status

Pre-alpha (`0.1.0`), so the API may change. The main send features, receiving, media download, pairing-code login and session restore were checked manually against WhatsApp. Termux and Pterodactyl installs are not tested.

## Security

The session folder gives full access to the linked account. Never commit or share it.

## License

MIT. Third-party credits are in `THIRD_PARTY_NOTICES.md`.
