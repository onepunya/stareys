# Parity with Baileys

This checklist tracks Stareys parity against Baileys 7.3.1 (socket events and
methods). Status: **ada** = available and emitted from incoming data,
**sebagian** = mapped/implemented but only partially wired or not verified on
real WhatsApp, **belum** = not implemented.

## Socket events

| Baileys event | Stareys event | Status |
|---|---|---|
| connection.update | connection_update (+ connected/disconnected/qr_code) | ada |
| creds.update | creds_update | ada |
| lid-mapping.update | lid_mapping_update | ada |
| messages.upsert | message | ada |
| messages.update | messages_update | ada (sent/read status now from receipts) |
| messages.delete | messages_delete | ada |
| messages.media-update | messages_media_update | ada |
| messages.reaction | messages_reaction | ada |
| message-receipt.update | message_receipt_update | ada |
| message-capping.update | message_capping_update | ada |
| message.decrypted | message_decrypted | ada (engine-only) |
| tctoken.update | tctoken_update | ada (engine-only) |
| history.sync_error | history_sync_error | ada (engine-only) |
| app_state.sync | app_state_sync | ada (engine-only) |
| app_state.keys | app_state_keys | ada (engine-only) |
| app_state.sync_warning | app_state_sync_warning | ada (engine-only) |
| app_state.sync_error | app_state_sync_error | ada (engine-only) |
| app_state.key_share_error | app_state_key_share_error | ada (engine-only) |
| chats.upsert | chats_upsert | ada |
| chats.update | chats_update | ada |
| chats.delete | chats_delete | ada |
| chats.lock | chats_lock | ada |
| contacts.upsert | contacts_upsert | ada |
| contacts.update | contacts_update | ada (incl. picture changes) |
| presence.update | presence_update | ada |
| groups.upsert | groups_upsert | sebagian (w:gp2 create now) |
| groups.update | groups_update | sebagian (w:gp2 subject/desc/restrict/announce/invite/member_add_mode/approval now) |
| group-participants.update | group_participants_update | sebagian (w:gp2 add/remove/promote/demote/modify/leave now) |
| group.join-request | group_join_request | sebagian (created/revoked membership requests now) |
| group.member-tag.update | group_member_tag_update | belum |
| messaging-history.set | messaging_history_set | ada |
| messaging-history.status | messaging_history_status | ada |
| settings.update | settings_update | ada |
| call | call | ada |
| labels.edit | labels_edit | ada |
| labels.association | labels_association | ada |
| blocklist.set | blocklist_set | ada |
| blocklist.update | blocklist_update | ada |
| agent.update | agent_update | sebagian (app-state deviceAgent now) |
| chat-assignment.update | chat_assignment_update | sebagian (app-state agentChatAssignment now) |
| newsletter.reaction | newsletter_reaction | ada |
| newsletter.view | newsletter_view | ada |
| newsletter-participants.update | newsletter_participants_update | ada |
| newsletter-settings.update | newsletter_settings_update | ada |

Internal websocket `error` event stays raw-only.

## Socket methods (Client public)

| Baileys method | Stareys method | Status |
|---|---|---|
| sendMessage | send_message / send | ada |
| sendButtons | send_buttons | ada |
| sendMedia (image/video/audio/document/sticker) | send_image/send_video/send_audio/send_document/send_sticker | ada |
| PTV video note | send_video(ptv=True) / send_ptv | ada |
| react | react | ada |
| editMessage | edit_message | ada |
| deleteMessage | delete_message | ada |
| markRead | mark_read | ada |
| downloadMedia | download_media | ada |
| sendTyping/sendRecording | send_typing/send_recording | ada |
| rejectCall | reject_call | ada |
| updateProfilePicture | update_profile_picture | ada (JPEG conversion) |
| removeProfilePicture | remove_profile_picture | ada |
| updateGroupSubject/Description/Settings | update_group_subject/update_group_description/update_group_setting | ada |
| updateGroupParticipants | update_group_participants | ada |
| profilePictureUrl | profile_picture_url | ada |
| groupMetadata | group_metadata | ada |
| leaveGroup | leave_group | ada |

## Notes

- "lolos test offline" only. Real WhatsApp verification not performed.
- Third-party notices: see THIRD_PARTY_NOTICES.md.
