"""Public event namespace for Stareys.

Values are Stareys event identifiers. Raw upstream Baileys event names are
different (for example ``messages.upsert``) and stay available through the
raw-event interface. The mapping below is audited against the pinned Baileys
version by an earlier audit; every event declared in the pinned
Baileys event map must map to a Stareys identifier.

``Events.UNKNOWN`` is a fallback identifier for upstream events without a
Stareys mapping. It is not an upstream event and is not in ``ALL_EVENTS``.
"""

from __future__ import annotations


class Events:
    """Stareys event identifiers used with ``client.on(...)``."""

    # Connection, credentials, session
    CONNECTION_UPDATE = "connection_update"
    CONNECTED = "connected"  # derived from connection.update (connection == "open")
    DISCONNECTED = "disconnected"  # derived from connection.update (connection == "close")
    QR_CODE = "qr_code"  # derived from connection.update when a QR string is present
    PAIRING_CODE = "pairing_code"  # derived from Client.request_pairing_code()
    CREDS_UPDATE = "creds_update"
    LID_MAPPING_UPDATE = "lid_mapping_update"

    # Messages
    MESSAGE = "message"  # upstream messages.upsert
    MESSAGES_UPDATE = "messages_update"
    MESSAGES_DELETE = "messages_delete"
    MESSAGES_MEDIA_UPDATE = "messages_media_update"
    MESSAGES_REACTION = "messages_reaction"
    MESSAGE_RECEIPT_UPDATE = "message_receipt_update"
    MESSAGE_CAPPING_UPDATE = "message_capping_update"

    # Engine-only events (not in the Baileys event map)
    MESSAGE_DECRYPTED = "message_decrypted"  # upstream message.decrypted
    TCTOKEN_UPDATE = "tctoken_update"  # upstream tctoken.update
    HISTORY_SYNC_ERROR = "history_sync_error"  # upstream history.sync_error
    APP_STATE_SYNC = "app_state_sync"  # upstream app_state.sync
    APP_STATE_KEYS = "app_state_keys"  # upstream app_state.keys
    APP_STATE_SYNC_WARNING = "app_state_sync_warning"  # upstream app_state.sync_warning
    APP_STATE_SYNC_ERROR = "app_state_sync_error"  # upstream app_state.sync_error
    APP_STATE_KEY_SHARE_ERROR = "app_state_key_share_error"  # upstream app_state.key_share_error

    # Chats, contacts, presence
    CHATS_UPSERT = "chats_upsert"
    CHATS_UPDATE = "chats_update"
    CHATS_DELETE = "chats_delete"
    CHATS_LOCK = "chats_lock"
    CONTACTS_UPSERT = "contacts_upsert"
    CONTACTS_UPDATE = "contacts_update"
    PRESENCE_UPDATE = "presence_update"

    # Groups
    GROUPS_UPSERT = "groups_upsert"
    GROUPS_UPDATE = "groups_update"
    GROUP_PARTICIPANTS_UPDATE = "group_participants_update"
    GROUP_JOIN_REQUEST = "group_join_request"
    GROUP_MEMBER_TAG_UPDATE = "group_member_tag_update"

    # History and settings sync
    MESSAGING_HISTORY_SET = "messaging_history_set"
    MESSAGING_HISTORY_STATUS = "messaging_history_status"
    SETTINGS_UPDATE = "settings_update"

    # Calls, labels, blocklist, business, newsletters
    CALL = "call"
    LABELS_EDIT = "labels_edit"
    LABELS_ASSOCIATION = "labels_association"
    BLOCKLIST_SET = "blocklist_set"
    BLOCKLIST_UPDATE = "blocklist_update"
    AGENT_UPDATE = "agent_update"
    CHAT_ASSIGNMENT_UPDATE = "chat_assignment_update"
    NEWSLETTER_REACTION = "newsletter_reaction"
    NEWSLETTER_VIEW = "newsletter_view"
    NEWSLETTER_PARTICIPANTS_UPDATE = "newsletter_participants_update"
    NEWSLETTER_SETTINGS_UPDATE = "newsletter_settings_update"

    # Fallback for upstream events that have no Stareys mapping. Handlers get the
    # RawEvent itself. This identifier is not an upstream event and is not part
    # of ALL_EVENTS; it exists so no upstream event is ever dropped silently.
    UNKNOWN = "unknown"


# Stareys event id -> upstream Baileys event name(s) that can produce it.
EVENT_SOURCES: dict[str, tuple[str, ...]] = {
    Events.CONNECTION_UPDATE: ("connection.update",),
    Events.CONNECTED: ("connection.update",),
    Events.DISCONNECTED: ("connection.update",),
    Events.QR_CODE: ("connection.update",),
    Events.PAIRING_CODE: (),
    Events.CREDS_UPDATE: ("creds.update",),
    Events.LID_MAPPING_UPDATE: ("lid-mapping.update",),
    Events.MESSAGE: ("messages.upsert",),
    Events.MESSAGES_UPDATE: ("messages.update",),
    Events.MESSAGES_DELETE: ("messages.delete",),
    Events.MESSAGES_MEDIA_UPDATE: ("messages.media-update",),
    Events.MESSAGES_REACTION: ("messages.reaction",),
    Events.MESSAGE_RECEIPT_UPDATE: ("message-receipt.update",),
    Events.MESSAGE_CAPPING_UPDATE: ("message-capping.update",),
    Events.MESSAGE_DECRYPTED: ("message.decrypted",),
    Events.TCTOKEN_UPDATE: ("tctoken.update",),
    Events.HISTORY_SYNC_ERROR: ("history.sync_error",),
    Events.APP_STATE_SYNC: ("app_state.sync",),
    Events.APP_STATE_KEYS: ("app_state.keys",),
    Events.APP_STATE_SYNC_WARNING: ("app_state.sync_warning",),
    Events.APP_STATE_SYNC_ERROR: ("app_state.sync_error",),
    Events.APP_STATE_KEY_SHARE_ERROR: ("app_state.key_share_error",),
    Events.CHATS_UPSERT: ("chats.upsert",),
    Events.CHATS_UPDATE: ("chats.update",),
    Events.CHATS_DELETE: ("chats.delete",),
    Events.CHATS_LOCK: ("chats.lock",),
    Events.CONTACTS_UPSERT: ("contacts.upsert",),
    Events.CONTACTS_UPDATE: ("contacts.update",),
    Events.PRESENCE_UPDATE: ("presence.update",),
    Events.GROUPS_UPSERT: ("groups.upsert",),
    Events.GROUPS_UPDATE: ("groups.update",),
    Events.GROUP_PARTICIPANTS_UPDATE: ("group-participants.update",),
    Events.GROUP_JOIN_REQUEST: ("group.join-request",),
    Events.GROUP_MEMBER_TAG_UPDATE: ("group.member-tag.update",),
    Events.MESSAGING_HISTORY_SET: ("messaging-history.set",),
    Events.MESSAGING_HISTORY_STATUS: ("messaging-history.status",),
    Events.SETTINGS_UPDATE: ("settings.update",),
    Events.CALL: ("call",),
    Events.LABELS_EDIT: ("labels.edit",),
    Events.LABELS_ASSOCIATION: ("labels.association",),
    Events.BLOCKLIST_SET: ("blocklist.set",),
    Events.BLOCKLIST_UPDATE: ("blocklist.update",),
    Events.AGENT_UPDATE: ("agent.update",),
    Events.CHAT_ASSIGNMENT_UPDATE: ("chat-assignment.update",),
    Events.NEWSLETTER_REACTION: ("newsletter.reaction",),
    Events.NEWSLETTER_VIEW: ("newsletter.view",),
    Events.NEWSLETTER_PARTICIPANTS_UPDATE: ("newsletter-participants.update",),
    Events.NEWSLETTER_SETTINGS_UPDATE: ("newsletter-settings.update",),
}

# Events that Stareys dispatches explicitly instead of mapping 1:1 from an upstream
# event: connected, disconnected and qr_code come from connection.update;
# pairing_code comes from Client.request_pairing_code().
DERIVED_EVENTS: frozenset[str] = frozenset(
    {Events.CONNECTED, Events.DISCONNECTED, Events.QR_CODE, Events.PAIRING_CODE}
)

# Upstream events emitted by the bundled engine that are not in the pinned
# Baileys event map. They still map to Stareys events.
ENGINE_EXTRA_UPSTREAM: frozenset[str] = frozenset(
    {
        "message.decrypted",
        "tctoken.update",
        "history.sync_error",
        "app_state.sync",
        "app_state.keys",
        "app_state.sync_warning",
        "app_state.sync_error",
        "app_state.key_share_error",
    }
)

ALL_EVENTS: frozenset[str] = frozenset(EVENT_SOURCES)
# Events accepted by ``client.on``: mapped events plus the UNKNOWN fallback.
HANDLER_EVENTS: frozenset[str] = ALL_EVENTS | {Events.UNKNOWN}

# upstream Baileys event name -> primary Stareys event identifier
UPSTREAM_TO_EVENT: dict[str, str] = {}
# upstream Baileys event name -> every Stareys event it can produce (primary first)
UPSTREAM_TO_EVENTS: dict[str, tuple[str, ...]] = {}
for _stareys_event, _upstreams in EVENT_SOURCES.items():
    for _upstream in _upstreams:
        UPSTREAM_TO_EVENTS.setdefault(_upstream, ())
        UPSTREAM_TO_EVENTS[_upstream] += (_stareys_event,)
        if _stareys_event not in DERIVED_EVENTS:
            UPSTREAM_TO_EVENT[_upstream] = _stareys_event


def upstream_for(event: str) -> str:
    """Return the primary upstream Baileys event name for a Stareys event id."""
    return EVENT_SOURCES[event][0]


def events_for_upstream(name: str) -> tuple[str, ...]:
    """Return the Stareys event ids for an upstream Baileys event name."""
    return UPSTREAM_TO_EVENTS.get(name, ())


__all__ = [
    "Events",
    "EVENT_SOURCES",
    "DERIVED_EVENTS",
    "ENGINE_EXTRA_UPSTREAM",
    "ALL_EVENTS",
    "HANDLER_EVENTS",
    "UPSTREAM_TO_EVENT",
    "UPSTREAM_TO_EVENTS",
    "upstream_for",
    "events_for_upstream",
]
