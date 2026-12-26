# Client

`stareys.Client` is the entry point. It runs the bundled PyLeys engine in the
same Python process and the same asyncio loop.

> Status: pre-alpha (`0.1.0`). Lifecycle, events, QR and pairing-code
> login, session persistence, text sending, media sending, web-view buttons
> and rich HTML, message actions, presence helpers and generic `send()` are
> implemented on the bundled engine. Offline tests cover validation, fake
> engine wiring and error paths. A real phone login and a successful send
> against WhatsApp are not tested in this repository.

## Create a client

```python
from stareys import Client, Events

client = Client("session")
```

| Argument | Default | Meaning |
| --- | --- | --- |
| `session` | `"session"` | Directory for authentication state and the local chat cache. |
| `auto_connect` | `True` | `False` creates the engine without connecting to the network; call `await client.connect()` to connect. |
| `reconnect` | `True` | Let the engine reconnect after an unexpected close. `False` disables automatic reconnect. |
| `config` | engine default | A `stareys.SocketConfig` for the engine (browser identity, timeouts, reconnect delays, and more). |
| `store_path` | `<session>/stareys.sqlite3` | Where the local chat/contact cache database lives. |
| `event_queue_size` | `1024` | Bounded queue between the engine listener and the dispatcher. When full, the oldest event is dropped and `client.dropped_events` increases. |
| `log_level` | `"silent"` | Accepted for compatibility with earlier releases. |
| `logger` | `stareys.client` | Python logger used by the client. |

Options are checked in the constructor: `session` must be a non-empty string or
path-like object (`TypeError` for another type, `ValueError` for an empty
string); `auto_connect` and `reconnect` must be `bool`; `log_level` must be one
of `fatal`, `error`, `warn`, `info`, `debug`, `trace`, `silent`;
`event_queue_size` must be an `int` of at least 1; `store_path` must be a string,
path-like object, or `None`.

## Lifecycle

```python
await client.start()     # load session, create engine, start dispatcher
...
await client.stop()      # close connection, stop dispatcher, release engine
```

- `client.run()` blocks until the client stops or the process is interrupted
  (for example Ctrl+C). It calls `start()` and `stop()` for you.
- `async with client:` starts on enter and stops on exit.
- `stop()` is idempotent. It is safe to call from inside a handler.
- Starting an already running client, or starting while a start is still in
  progress, raises `ClientStateError`.
- If `start()` fails (for example because the session path is a file), the
  client is not left running and can be started again.
- `stop(timeout=10.0)` waits up to `timeout` seconds for the engine to close.
  A non-number timeout raises `TypeError`; zero or less raises `ValueError`.
- `client.is_running` is `True` between `start()` and `stop()`.
- `client.is_connected` is `True` after a `connection.update` with
  `connection == "open"` and before `"close"`.
- `client.info` returns `{"engine": "pyleys", "pyleys": ..., "python": ...}`
  after start.
- `client.engine` is the underlying engine client (for features that Stareys
  does not wrap yet), or `None` before start.

## Login

```python
@client.on(Events.QR_CODE)
async def on_qr(event):
    print(event.qr)

@client.on(Events.PAIRING_CODE)
async def on_pairing(event):
    print(event.code)

await client.start()                       # begins connecting in the background
code = await client.request_pairing_code("628123456789")
```

`request_pairing_code(phone_number, custom_code=None)` needs the client to be
running. The phone number is digits only (international format, no `+` or
spaces). It returns the code and also dispatches `Events.PAIRING_CODE`.
Custom codes are not supported by the engine: a valid 8-character `custom_code`
raises `NotImplementedError`. An already linked session raises
`ClientStateError`.

## Events

- `@client.on(Events.X)` gets converted Python objects; see
  [events.md](events.md).
- `@client.on_raw("messages.upsert")` gets the exact upstream engine event as a
  `RawEvent(name, data, raw)`.
- `@client.on_raw()` gets every subscribed upstream event.
- Upstream events without a Stareys mapping go to `Events.UNKNOWN`, log a
  warning once, and are counted in `client.unmapped_events`.
- Handlers run in registration order. An exception in one handler is logged
  and does not stop the other handlers.

## Sending text

```python
sent = await client.send_message("628123456789@s.whatsapp.net", "hello")
await client.reply(event, "echo")                      # event: MessageEvent
```

- `jid` must be a non-empty string.
- `text` must be a non-empty string.
- `quoted` accepts a `Message`, a `MessageEvent` (its first message) or a raw
  WAMessage mapping with `key.remoteJid` and `key.id`.
- They return a `Message` with the sent message key and text.
- Before `start()` they raise `ClientStateError`. A missing login or engine
  error raises `BridgeCallError` and leaves the client usable.

## Sending media

`send_image`, `send_video`, `send_audio`, `send_document`, `send_sticker` accept
a local file path (`str` or `Path`) or bytes (`bytes`, `bytearray`,
`memoryview`).

- `caption` (image, video, document), `mimetype` (all), `filename` (document;
  defaults to the file name), and `quoted` (all) are optional.
- MIME type defaults to a guess from the file name, or `application/octet-stream`
  for documents. It is not guessed for other media types.
- Empty sources raise `ValueError`; a missing file raises `FileNotFoundError`; a
  directory raises `IsADirectoryError`; other types raise `TypeError`.
- With FFmpeg on `PATH`, the engine may normalize outgoing media; without it,
  media are sent as given.

## Generic `send()`

`await client.send(jid, content, quoted=..., **options)` passes one engine
content mapping to the engine and returns the sent `Message`. Examples:

```python
await client.send(jid, {"buttons": {"text": "Pick", "buttons": [{"text": "Yes", "id": "yes"}]}})
await client.send(jid, {"list": {"description": "Pick", "button_text": "Open", "sections": [...]}})
await client.send(jid, {"poll": {"name": "Lunch?", "options": ["Rice", "Noodles"]}})
await client.send(jid, {"reaction": {"key": event.key.raw, "text": "👍"}})
await client.send(jid, {"edit": {"key": event.key.raw, "text": "new text"}})
await client.send(jid, {"delete": event.key.raw})
```

Message keys may be raw WAMessage mappings (`{"remoteJid": ..., "id": ...}`),
`MessageKey` objects, or raw Stareys message dictionaries. Extra keyword
arguments go to the engine send options (for example `mentions`, `view_once`,
`timeout_s`). Invalid content or an engine error raises `BridgeCallError`.

## Web buttons and rich HTML

```python
await client.send_buttons(
    jid,
    "Choose a language",
    [{"id": "lang_en", "text": "English"}, {"id": "lang_id", "text": "Indonesia"}],
    header="Menu", footer="Bot",
)
await client.send_rich_html(jid, "<h1>Hello</h1>", title="Card")
```

- `send_buttons(jid, text, buttons, header=..., footer=..., quoted=...)` sends a
  native-flow message. Short buttons need `id` and `text` (or `label`) and
  become `quick_reply` buttons. Raw buttons need `name` and optional `params`
  (for example `single_select`). A tap arrives as the message text: its id for
  a quick reply.
- `send_rich_html(jid, html, title="", quoted=..., force_forwarded=True)` sends
  an HTML card. `html` must be at most 256 KiB. Old WhatsApp clients may show
  no card; test on the target phone.
- Both need a running client; a missing login or engine error raises
  `BridgeCallError`.

## Message actions and presence

```python
await client.react(event, "👍")                    # empty emoji removes it
await client.edit_message(sent, "new text")
await client.delete_message(sent)
await client.mark_read(event)

data = await client.download_media(event)        # bytes

await client.send_typing(jid, True)              # False hides it
await client.send_recording(jid, True)
await client.reject_call("CALL1", "628123456789@s.whatsapp.net")
```

- `react`, `edit_message`, `delete_message` take a `Message`, a `MessageEvent`,
  a `MessageKey` or a raw WAMessage mapping. They use the message's chat unless
  `jid` is given.
- `mark_read` takes one message/key or a list of them.
- `download_media(message, max_bytes=..., timeout_s=30.0)` decrypts media from
  a received message. A message without media raises `ValueError`.
- `reject_call(call, call_from=None, call_creator=None)` takes a call id or a
  mapping with `id` and `from` fields.

## Exceptions

- `StareysError`: base class.
- `ClientStateError`: lifecycle call is not valid now, or the session is
  already linked.
- `RuntimeStartError`: the engine could not start (for example a bad session
  path or missing dependency).
- `RuntimeUnavailableError`: the bundled engine or its dependencies are
  missing.
- `BridgeCallError`: an engine call failed (send, pairing code, web buttons,
  message actions, download, presence, call reject).
