# Stareys

**Python library for WhatsApp.**

![Python](https://img.shields.io/badge/python-3.11%2B-blue)
![License](https://img.shields.io/badge/license-MIT-green)
![Status](https://img.shields.io/badge/status-pre--alpha-orange)

Stareys speaks the WhatsApp Web Multi-Device protocol in a single Python process. It runs on a bundled copy of [PyLeys](https://github.com/Elang-elang/PyLeys), which is inspired by [Baileys](https://github.com/WhiskeySockets/Baileys).

> **Unofficial.** Stareys is not affiliated with WhatsApp or Meta. Using unofficial clients may violate WhatsApp's Terms of Service and can get a number banned. Do not use it for spam.

## Features

- QR and pairing-code login, with saved sessions and auto-reconnect
- Typed events, plus raw Baileys-shaped events
- Text, image, video, audio, document and sticker messages
- Round video notes (PTV), profile/group picture updates
- Reply, react, edit, delete, mark as read, typing indicator
- Buttons, rich HTML, polls, media download
- Incoming group, contact picture, and message status updates

## Install

```bash
pip install git+https://github.com/onepunya/stareys
```

On Termux (not tested yet):

```bash
pkg install git python python-cryptography python-pillow
python -m venv --system-site-packages .venv
source .venv/bin/activate
pip install git+https://github.com/onepunya/stareys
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

## Events tutorial

Register a handler with `@client.on(Events.NAME)`.

```python
from stareys import Client, Events

client = Client("session")


@client.on(Events.GROUP_PARTICIPANTS_UPDATE)
async def members(event):
    data = event.payload
    people = ", ".join(p["id"].split("@")[0] for p in data["participants"])
    print(data["action"], people, data["id"])


@client.on(Events.GROUPS_UPDATE)
async def group_info(groups):
    for group in groups:
        print(group.id, group.raw)


@client.on(Events.CALL)
async def calls(event):
    print(event.payload)


@client.on_raw()          # every upstream event, Baileys names
async def everything(event):
    print(event.name)
```

What a handler receives depends on the event: chats, contacts and groups arrive as a tuple of typed objects; events without their own type arrive as an object with `.payload`. Typed objects keep the original data in `.raw`.

Do not log payloads of credential or app-state events. Handlers run one at a time, so move slow work into `asyncio.create_task`.

### Connection

| Event | When / payload |
|---|---|
| `CONNECTION_UPDATE` | `event.connection`, `event.qr` |
| `CONNECTED` | Connection opened |
| `DISCONNECTED` | Connection closed; `event.last_disconnect` |
| `QR_CODE` | `event.qr` |
| `PAIRING_CODE` | `event.code`, after `request_pairing_code()` |
| `CREDS_UPDATE` | `event.changed_fields` (saved automatically) |
| `LID_MAPPING_UPDATE` | LID to phone number mapping |

### Messages

| Event | When / payload |
|---|---|
| `MESSAGE` | New or synced messages: `event.messages`, `event.upsert_type` |
| `MESSAGES_UPDATE` | Status or content changes |
| `MESSAGES_DELETE` | Deleted messages |
| `MESSAGES_MEDIA_UPDATE` | Media re-upload result |
| `MESSAGES_REACTION` | Reactions |
| `MESSAGE_RECEIPT_UPDATE` | Delivered / read receipts |
| `MESSAGE_CAPPING_UPDATE` | Account message limit info |

### Chats and contacts

| Event | When / payload |
|---|---|
| `CHATS_UPSERT` | New chats |
| `CHATS_UPDATE` | Chat changes |
| `CHATS_DELETE` | Deleted chats |
| `CHATS_LOCK` | Chat lock changes |
| `CONTACTS_UPSERT` | New contacts |
| `CONTACTS_UPDATE` | Contact or profile picture changes |
| `PRESENCE_UPDATE` | Typing / online: `event.chat_id`, `event.presences` |

### Groups

| Event | When / payload |
|---|---|
| `GROUPS_UPSERT` | Group created or joined |
| `GROUPS_UPDATE` | Subject, description, settings |
| `GROUP_PARTICIPANTS_UPDATE` | Add, remove, leave, promote, demote |
| `GROUP_JOIN_REQUEST` | Join requests |
| `GROUP_MEMBER_TAG_UPDATE` | Mapped only; not verified from incoming data |

### Calls, labels, blocklist, business, newsletter

| Event | When / payload |
|---|---|
| `CALL` | Incoming calls |
| `LABELS_EDIT` | Label edited |
| `LABELS_ASSOCIATION` | Label attached or removed |
| `BLOCKLIST_SET` | Full blocklist |
| `BLOCKLIST_UPDATE` | Block / unblock |
| `AGENT_UPDATE` | Business agents |
| `CHAT_ASSIGNMENT_UPDATE` | Chat assigned to an agent |
| `NEWSLETTER_REACTION` | Channel reaction |
| `NEWSLETTER_VIEW` | Channel views |
| `NEWSLETTER_PARTICIPANTS_UPDATE` | Channel members |
| `NEWSLETTER_SETTINGS_UPDATE` | Channel settings |

### Sync and diagnostics

| Event | When / payload |
|---|---|
| `MESSAGING_HISTORY_SET` | History sync data |
| `MESSAGING_HISTORY_STATUS` | History sync progress |
| `SETTINGS_UPDATE` | Account settings |
| `HISTORY_SYNC_ERROR` | History sync failed |
| `MESSAGE_DECRYPTED` | Low-level decrypt notice |
| `TCTOKEN_UPDATE` | Privacy token |
| `APP_STATE_SYNC` | App state sync |
| `APP_STATE_KEYS` | App state keys (secret) |
| `APP_STATE_SYNC_WARNING` | Sync warning |
| `APP_STATE_SYNC_ERROR` | Sync error |
| `APP_STATE_KEY_SHARE_ERROR` | Key share error |

## Documentation

- `docs/client.md`: client reference
- `docs/events.md`: event reference
- `examples/`: runnable examples

## Community

Questions and ideas: [Discussions](https://github.com/onepunya/stareys/discussions). Bugs: [Issues](https://github.com/onepunya/stareys/issues).

## Status

Pre-alpha (`0.1.0`), so the API may change. Not on PyPI yet. Group events and newer features are covered by offline tests; not every event has been verified on real WhatsApp. See `docs/PARITY.md`.

## Security

The session folder gives full access to the linked account. Never commit or share it.

## Credits and contributors

Maintained by **[onepunya](https://github.com/onepunya)**.

Built on:

| Project | Role |
|---|---|
| [PyLeys](https://github.com/Elang-elang/PyLeys) by Elang Muhammad | Bundled protocol engine |
| [aiowapy](https://github.com/aiowapy/aiowapy) | Adapted tests and fixtures |

Both are MIT-licensed. [Baileys](https://github.com/WhiskeySockets/Baileys) is the reference for behaviour and protobuf definitions. Full notices are in `THIRD_PARTY_NOTICES.md`.

## License

MIT. Third-party credits are in `THIRD_PARTY_NOTICES.md`.
