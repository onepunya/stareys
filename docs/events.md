# Events

Stareys has two event surfaces:

1. **Mapped events** through `@client.on(Events.X)`. These use Stareys event
   identifiers and converted Python objects.
2. **Raw upstream events** through `@client.on_raw("upstream.name")`. These use
   the upstream engine event name and a `RawEvent(name, data, raw)` object.

The bundled engine emits Baileys-style event names. Stareys listens to every
mapped upstream name plus a small set of extra engine events. Names that the
engine does not emit simply never fire. Upstream events without a Stareys
mapping go to `Events.UNKNOWN` and are counted in `client.unmapped_events`.

## Event identifiers

`Events` in `stareys/events.py` contains 48 identifiers: 44 mapped and 4 derived
events. Thirty-six mapped upstream names come from the pinned Baileys 7.3.1
event map. Eight more are engine-only names that Baileys does not declare:
`message.decrypted`, `tctoken.update`, `history.sync_error`, and
`app_state.sync`, `app_state.keys`, `app_state.sync_warning`,
`app_state.sync_error`, `app_state.key_share_error`.

- Engine debug and internal error names stay raw-only through `on_raw()`:
  `frame*`, `node*`, `presence`, `message`, `message.decode_error`,
  `message.decrypt_error`, `message.proto_error`,
  `sender_key.distribution_error`, `newsletter.message_error`.
- The only Baileys event with no Stareys mapping is the internal websocket
  `error` event, which is not part of the Baileys socket event map.

- `Events.CONNECTED` and `Events.DISCONNECTED` come from `connection.update`
  (`connection == "open"` and `connection == "close"`). They are dispatched in
  addition to `Events.CONNECTION_UPDATE`.
- `Events.QR_CODE` comes from `connection.update` when the payload has a `qr`
  string.
- `Events.PAIRING_CODE` comes from `client.request_pairing_code()`.
- `Events.CALL` maps the upstream `call` event. The engine emits it as a list
  of call objects.
- `Events.UNKNOWN` is a fallback, not an upstream event. It receives a
  `RawEvent` for any upstream name without a Stareys mapping.

The full list and the upstream mapping are in `stareys/events.py`; the
inventory in `docs/event_inventory.json` records the mapping and fixture
coverage.

## Payload conversion

The engine emits Python objects (dataclasses, protobuf messages, exceptions).
`stareys/convert.py` turns them into JSON-safe dictionaries with Baileys field
names, so the typed classes in `stareys/types.py` stay stable:

- `messages.upsert` -> `{"messages": [{"key": {"remoteJid", "fromMe", "id",
  "participant"}, "message": {...}, "messageTimestamp", "pushName"}], "type",
  "requestId"}`. The protobuf message is converted with camelCase field names.
- `connection.update` -> `{"connection", "qr", "isNewLogin", "lastDisconnect"}`.
- `creds.update` -> a summary without secrets (`me`, `account`, `platform`,
  `registered`, `pairing_code`). The typed `CredentialsUpdate` exposes only the
  changed field names.
- bytes become `{"__type": "Buffer", "data": "<base64>"}`; exceptions become
  `{"name", "message"}`.
- other dataclasses keep their field names. Typed events keep the converted
  payload in `.raw`.

## Parity tests

`tests/test_event_parity.py` runs offline:

- `tests/fixtures/event_payloads.json` holds one synthetic payload for each of
  the 44 mapped upstream events, shaped like the Baileys TypeScript event map.
- Each fixture goes through `Client._handle_engine_event()` (the same
  conversion, queue and dispatcher path as a real engine event) and must reach
  its Stareys event id(s) with the expected Python type.
- The raw handler must receive the payload unchanged, with valid JSON text.
- `creds.update` must not expose secret values.
- An unknown upstream name must reach `Events.UNKNOWN` and be counted.

The fixtures are synthetic and not captured from WhatsApp.

## Real engine payloads

The bundled engine also has its own tests for message decoding, group metadata,
history, and app-state processing in `tests/engine/`. Real WhatsApp payload
shapes can differ from the synthetic fixtures; report any gap with the raw
event.
