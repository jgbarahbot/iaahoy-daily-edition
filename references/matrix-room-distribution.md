# Matrix room distribution for the daily podcast

The user's room for the daily podcast is **"IA Abierta Hoy"** — room ID
**`!hK-XB2QsjCPjdN2O3ICgw-Vt7KN3DxZ-gIVifoHKmoc`** (no server suffix in the
sync; the matrix.org proxy strips it, so use the bare ID in API calls).
The posting account is **`@jgbarah_bot:matrix.org`**.
The room is **NOT encrypted** (the dedicated post device can read state and
send successfully). The bot auto-joined the invite (inviter = user, who is
in `MATRIX_ALLOWED_USERS`).

**Status: VERIFIED.** Both the written daily summary (with URL)
and the podcast MP3 have been sent to this room; the daily automation is live
in the `iaahoy-verify` cron. The room receives exactly those two items per
day — nothing else.

## Reader-facing join link (site masthead CTA)
- The room's alias is **`#iaahoy:matrix.org`** (added by the user 2026-12-08,
  who specified the join URL for the site): the masthead CTA
  «Recibe un resumen diario en Matrix (Element)» links
  `https://matrix.to/#/#iaahoy:matrix.org` — use that URL verbatim.
- Prefer the alias URL for human-facing links (it resolves cleanly; a bare
  room ID is machine-shaped).
- An anonymous click only actually JOINS if the room's join rule is
  world-joinable — confirm that before promising readers frictionless access;
  a private room will show the landing page but ask for an invite.
- Do not gate publishing on validating the alias via matrix.to's API: probing
  `https://matrix.to/api/v2/alias/<alias>` returned the SPA's HTML (HTTP 200),
  not JSON — that path carries no signal. The user-specified URL is the source
  of truth; the real test is that the join landing page itself answers 200
  after the site ships.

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
- **matrix.org enforces a hard per-account device limit** (incident
  2026-12-16: the bot account hit it after ~70 days of one-device-per-run
  disposable logins — each login created a NEW device that stayed active
  server-side because it was never logged out). At the limit, every
  new-device login 403s with `M_FORBIDDEN "You have reached your hard
  device limit. Please visit your account page to sign some out."`
  (no endpoint on the client proxy can list or delete other devices).
  **Recurring automation must pin a FIXED `device_id` in the login body
  instead** (the post script uses `IAAHOYPOST`): the first run creates ONE
  permanent device, every later login just rotates its token — zero
  accumulation, and re-login on an existing device is allowed even at the
  limit. Unblocking the account itself is a USER action (sign out old
  devices on the matrix.org account page); after one slot frees, the next
  run's fixed-device login succeeds and the automation resumes on its own.
  **The pinned device does not help until it exists (observed 2026-12-18):**
  while the account is at the hard limit and the pinned `IAAHOYPOST` device
  has not yet been created, the pinned-device login is treated as a
  new-device creation and 403s with the SAME "hard device limit" error —
  indistinguishable from a disposable-device failure. If the 10:45 verify
  keeps hitting it for consecutive days, the slot was never freed: tell the
  user to sign out old devices on the matrix.org account page; each failed
  day's `<TODAY>.summary.txt` stays on disk, and one re-run of
  `post_podcast_to_matrix.py` (with `--summary <file>` for a prior day)
  completes the room post after the fix — the site edition never depends on
  the room post.
- NEVER log in with the gateway's `MATRIX_DEVICE_ID`: a re-login on the same
device can invalidate the running gateway session (the bot going silent
while it serves the user is the failure mode to avoid).
- When done: remove the scratch token file. (The temp device itself can't be
deleted after the fact on this deployment — see the cleanup caveat under
"Sending the summary + podcast".)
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

## Sending the summary + podcast (VERIFIED)
- The room is **unencrypted** — the dedicated fixed-device login path works
  end-to-end.
  Each day it receives TWO events, in order: first the **written daily
  summary** (`msgtype: m.text`, with the site URL `https://jgbarahbot.github.io/iaahoy/`
  appended to its end by the script), then the **podcast**
  (`POST /_matrix/media/v3/upload` (filename `podcast.mp3`, content-type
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
- **Writing a Python client for this:** if one helper method does BOTH the
  token-less `POST /_matrix/client/v3/login` and the later authed calls,
  guard `hdrs['Authorization'] = 'Bearer ' + tok` behind `if tok is not None:`
  — the login request carries no token yet, and unconditionally concatenating
  it crashes with `TypeError: can only concatenate str (not "NoneType") to
  str` on the very first request.
- Encrypted room: do NOT send from a fresh (non-gateway) device — it holds
  no room keys and the room would stay unreadable to its members.
  Let the GATEWAY's device (which holds the keys) post instead: a cron
  delivery targeted at `matrix:<room_id>` or a `MEDIA:` message in that
  room. After posting, read the event back (it should appear in the next
  sync's timeline) before reporting success.
- **Daily automation (IN PLACE):** the 10:45 `iaahoy-verify` cron
  (id `2a1b79015a05`) works like this:
  1. It composes the day's written summary **once** (Spanish, covering ONLY
     today's content, read from `editions/<TODAY>.json`) with a fixed shape
     and overwrites **`/home/jgb/.hermes/projects/iaahoy/editions/<TODAY>.summary.txt`**
     (no URL in the file — the script appends it):
     - a **"Portada"** line — the day's main (lead) news: its title, then a
       summary of roughly **200 characters**;
     - a **"Noticias"** section — the day's remaining news, **grouped by
       section** (section name, then its items as short one-line bullets).
       Each news line uses the note's title **without any source attribution**:
       if a title starts with a source like `En r/LocalLLM:` or
       `En r/LocalLLaMA:` (or similar), drop that prefix and keep only the
       news title itself. A leading `En directo:` is a FORMAT descriptor, not
       a source — keep it. (Titles are plain text: `*term*` asterisks stripped.)
  2. It runs **`/home/jgb/.hermes/projects/iaahoy/scripts/post_podcast_to_matrix.py`**.
     With ONE login on its fixed dedicated device (`IAAHOYPOST`) the script
     sends, in order, (a) that summary file as `m.text` with the site URL
     `https://jgbarahbot.github.io/iaahoy/` appended to its end, then
     (b) `build/podcast.mp3` as `m.audio`; it verifies both against the room
     timeline and wipes the temp token, then prints one `STATUS: OK|FAIL`
     line.
  - **Scope (user's standing rule):** the "IA Abierta Hoy" room receives
    **only the written summary (with URL) and the podcast** — nothing else
    (no digests, no cover, no other content).
  - The job's `deliver:` stays **`matrix:!eUYNnYgGPkUtYnQhvF:matrix.org`
    (Hermes)**, but the final message there is now a **SHORT one-liner only**:
    a "done" notice (with the site URL) on success, or the specific error on
    failure. The full summary is NOT pasted into the Hermes room, and errors
    are reported ONLY to Hermes (never to the "IA Abierta Hoy" room).
  - The script logs in on its fixed dedicated device each run and never
    touches `MATRIX_DEVICE_ID`, so the live gateway session is undisturbed.
    On FAIL the verify step retries the script once, then reports the error
    to Hermes; it never blocks or drops the day's site publication.
## Redacting messages (2026-12-30, edition 84 pill fix)
- The matrix.org edge — **both** the `matrix-client.matrix.org` proxy and
  direct `https://matrix.org` — does **not** route the standard redact
  endpoint: `PUT /_matrix/client/v3/rooms/<id>/redact/<eid>` returns
  `405 {"errcode":"M_UNRECOGNIZED","error":"Unrecognized request"}`. Older
  version prefixes (`v1`, `v1.1`, `v2`) answer 404 (the edge serves `/v3`
  only). Same edge-allowlist class as the 403s on `/state` and
  `joined_members` and the M_UNRECOGNIZED on directory (above).
- **Working alternative (verified 2026-12-30):** a redaction is
  deliverable through the ALLOWED `/send/` path — on the user's own
  homeserver domain (direct `https://matrix.org`, same fixed-device
  token), `PUT /_matrix/client/v3/rooms/<id>/send/m.room.redaction/<txn>`
  with body `{"redacts": "<target_event_id>", "reason": "…"}`. The target
  event then shows `unsigned.redacted_because` in the timeline (clients
  render it as redacted). `scripts/redact_today.py` implements this as a
  fallback: it tries the proxy's `/redact/` first, and on 405 /
  M_UNRECOGNIZED retries the `/send/` method against `https://<user's
  server>`.
- Use case: swapping a day's pair (redact the old summary + mp3, re-post
  the updated pair) keeps the room at EXACTLY two visible items per day —
  the redaction events themselves are structural, not content.

- Cleanup caveat: the matrix.org client proxy does **not** expose
  `/_matrix/client/v3/delete_devices` (404), so devices created this way
  cannot be deleted by the bot — the fixed post device therefore stays on
  the account's device list **on purpose** (it holds no e2ee keys; each run
  only wipes the scratch token file). If it ever needs removing, that is a
  one-time USER action on the matrix.org account page.
