# Matrix room distribution for the daily podcast

The user's room for the daily podcast is **"IA Abierta Hoy"** — room ID
**`!hK-XB2QsjCPjdN2O3ICgw-Vt7KN3DxZ-gIVifoHKmoc`** (no server suffix in the
sync; the matrix.org proxy strips it, so use the bare ID in API calls).
The posting account is **`@jgbarah_bot:matrix.org`**.
The room is **NOT encrypted** (the disposable device could read state and
send successfully). The bot auto-joined the invite (inviter = user, who is
in `MATRIX_ALLOWED_USERS`).

**Status: VERIFIED.** The podcast MP3 was uploaded and sent to this room on
2026-12-02 (event `$Y5xpBuk3aJ09ITQMhq9ybOOvxsIvHbNVOh2sB6WviJw`); the user
confirmed seeing the bot in the room. The send path below is exercised, not
a plan.

## Bot Matrix credentials (for one-off API work)
- All in `~/.hermes/.env`: `MATRIX_HOMESERVER` (matrix-client.matrix.org),
  `MATRIX_USER_ID`, `MATRIX_PASSWORD`, `MATRIX_DEVICE_ID`,
  `MATRIX_E2EE_MODE` (optional), `MATRIX_ENCRYPTION` (true),
  `MATRIX_HOME_ROOM`, `MATRIX_ALLOWED_USERS` (= the user's own MXID).
- The gateway's LIVE access token is in memory only (on disk there is just
  the e2ee `~/.hermes/platforms/matrix/store/crypto.db`) — so for one-off
  calls, log in a **disposable device**: `POST /_matrix/client/v3/login`
  with `m.login.password` (user/password from the .env) and a fresh
  `initial_device_name` (any unique string). Store the returned token in a
  scratch file with mode 0600.
- NEVER log in with the gateway's `MATRIX_DEVICE_ID`: a re-login on the same
device can invalidate the running gateway session (the bot going silent
while it serves the user is the failure mode to avoid).
- When done: delete the temp device (`POST /_matrix/client/v3/delete_devices`
with the password as auth) and remove the scratch token file.
- Never print the password or recovery key, even redacted-length.

## Finding a room: the matrix.org directory API is a dead end
- The matrix.org client proxy answers `M_UNRECOGNIZED` for
  `/_matrix/client/v1/directory/rm/<alias>` and `/_matrix/client/v1/publicRooms`
  (both on matrix-client.matrix.org and matrix.org) — alias resolution via
  these endpoints will not work; do not burn time retrying variants.
- The working discovery is a FULL sync: `GET /_matrix/client/v3/sync?timeout=0`
  (any valid token, disposable device included) → `rooms.join`,
  `rooms.invite`, `rooms.leave` list every room ID the account knows. Then
  `GET /rooms/<id>/state` (returns a BARE event list, not `{chunk:…}`) for
  `m.room.name` / `m.room.alias`, and `GET /rooms/<id>/joined_members` for
  the member list. Note: `/state` events carry NO `origin_ts`, and
  `/messages?dir=b` back-pagination on the proxy does not reliably reach the
  `m.room.create` event — do not use either to date rooms.
- Otherwise ask the user for the room ID (the `!…:matrix.org` string in
  Element's room info) — that unblocks everything.

## Hermes matrix adapter authorization (source of truth:
`~/.hermes/hermes-agent/plugins/platforms/matrix/adapter.py`)
- The bot **auto-joins an invite only when the inviter is authorized**
  (`MATRIX_ALLOWED_USERS`, or the profile YAML `allowed_users`); otherwise it
  logs `Matrix: rejecting invite to <room> from unauthorized user <mxid>`
  and leaves the invite pending. The user is in `MATRIX_ALLOWED_USERS`, so
  invites from the user's account are accepted automatically.
- `MATRIX_ALLOWED_ROOMS` is an OPTIONAL room whitelist (DMs exempt) and is
  NOT set — so nothing in the configuration blocks writing to a room the
  bot is in. “The bot can't write to the room” is a MEMBERSHIP problem,
  never a config problem: check membership before touching config.
- E2EE is per-room (`MATRIX_ENCRYPTION=true` enables it, mode optional):
  check the `m.room.encryption` state event before choosing a send path.

## Checklist: “the user invited the bot but it isn't in the room”
1. Disposable login + full sync → is the room in `rooms.invite` (pending)
or `rooms.join` (done)?
2. `journalctl --user -u hermes-gateway --since "<date>" --no-pager | grep -iE "invite"`
   → `invited to <room>` means the adapter accepted it (join follows within
   the next sync); `rejecting invite` means the inviter MXID is not in the
   allowlist.
3. NEITHER line and no pending invite → the invite was sent to a DIFFERENT
   MXID (Element search can resolve a display name to another user — hyphen
   vs underscore, other homeserver). Ask the user to check the room's
   Invited list for the exact MXID and re-invite the exact
   `@jgbarah_bot:matrix.org`; or take the room ID and try
   `POST /_matrix/client/v3/join/<id>` (works when the room is
   world-joinable). Do not report “blocked by config” before this checklist
   is exhausted.

## Sending the podcast once the bot is in the room (VERIFIED 2026-12-02)
- The room is **unencrypted** — the disposable-device path works end-to-end:
  `POST /_matrix/media/v3/upload` (filename `podcast.mp3`, content-type
  `audio/mpeg`) → `content_uri`, then
  `PUT /rooms/<id>/send/m.room.message/<txn>` with `msgtype: m.audio`,
  `url: content_uri`, **`body: "podcast.mp3"`** (required — the server
  rejects the send without it), `filename`, `info: {mimetype, size,
  duration_ms}` (duration from ffprobe) and a `caption` (edition date +
  link). Verify the send by reading the timeline back
  (`GET /rooms/<id>/messages?dir=b&limit=3`).
- Pitfall: the matrix.org proxy returns **403 Forbidden** on
  `GET /rooms/<id>/state` and `joined_members` for this room even though the
  bot is a member (the proxy restricts those endpoints); the timeline and
  send endpoints work fine. Don't treat the 403 as "not a member".
- Encrypted room: do NOT send from the disposable device — a fresh device
  holds no room keys and the room would stay unreadable to its members.
  Let the GATEWAY's device (which holds the keys) post instead: a cron
  delivery targeted at `matrix:<room_id>` or a `MEDIA:` message in that
  room. After posting, read the event back (it should appear in the next
  sync's timeline) before reporting success.
- **Daily automation (IN PLACE, 2026-12-02):** the 10:45 `iaahoy-verify` cron
  (id `2a1b79015a05`) now runs
  **`/home/jgb/.hermes/projects/iaahoy/scripts/post_podcast_to_matrix.py`**
  as its final step. That script does the whole disposable-device sequence
  (login → upload → `m.audio` send → timeline verify → token cleanup) and
  prints one `STATUS: OK|FAIL` line.
  - The job's `deliver:` stays **`matrix:!eUYNnYgGPkUtYnQhvF:matrix.org`
    (Hermes)** — the text summary, cover and all other output keep going
    there, exactly as before.
  - Scope (user's standing rule, 2026-12-02): **the "IA Abierta Hoy" room
    receives only the podcast MP3** — no digest, no summaries, no cover, no
    other content. The verify prompt states this so a future edit does not
    broaden it.
  - The script uses a fresh disposable login each run and never touches
    `MATRIX_DEVICE_ID`, so the live gateway session is undisturbed. On FAIL
    the verify step reports it in the Hermes summary (one retry) but never
    blocks or drops the day's delivery.
- Cleanup caveat: the matrix.org client proxy does **not** expose
  `/_matrix/client/v3/delete_devices` (404), so the disposable login cannot
  be deleted after the fact — it is harmless (no e2ee keys, and the token
  file is removed after each run). Only the scratch token file needs wiping.
