# Existing private panel installation (source-only; not deployed)

This directory contains public-safe code and synthetic tests. It does not contain
private panel source, Media PR #108, credentials, actual player identities, registry
contents, or a runnable private binding. No playback or deployment was performed.
Use only the existing `home_edge_exec` gateway; do not install another executor.

## Required private evidence before installation

On the private host, obtain the exact operator-supplied files from
`alanua/skeleton-media` PR #108, its reviewed commit ID, and a SHA256 inventory of
**every** supplied file. No PR head lookup, package download, network fetch, or
fallback version is allowed at startup or runtime. This repository deliberately
does not invent a commit hash or module/signature for unavailable source. Compare
that inventory independently to the supplier's inventory before importing it.
Keep files, inventory, binding, manifest, and panel backups outside this repository.
If the supplied HomeRemote/execute API does not meet the contracts below, stop;
do not implement a replacement player, HTTP transport, or executor.

Read the current private server and HTML locally. Identify the complete GET HA
state block and POST HA operations block, including their error handling and
returns. Confirm `from ha_light_controls import LightControl,ControlError`
(whitespace may differ), `Handler.ha_session()` validates the approved persistent
session and returns `(token, csrf)`, `session_key(token)` is SHA256, and
`ha_origin_ok()` checks origin. Confirm the POST block rejects missing/wrong CSRF,
non-JSON, oversize bodies, malformed JSON, unknown fields and invalid actions.
Never paste these files or blocks into an issue, log, or this repository.

Preflight the existing registered `home-edge-01` identity using the existing
read-only identity procedure and pinned SSH known-hosts/identity configuration.
Compare the remote identity to the registry; do not accept first-use host keys.
Read the operation registry through its existing reader and privately record the
full existing definition plus its hash. Confirm there is one authority for this
operation. Find the existing state writer and bind it as `write_receipt`; if it
exists it must be used. Record explicitly if no writer exists. Never invent a
second state store. Existing gateway idempotency/audit storage remains authoritative.

## Private bindings (required, reviewed against supplied files)

Create `exo_tv_private_bindings` privately, with no browser-accessible secrets:

* `make_remote(host, port, music_player_id, context_secret, dispatch)` adapts these
  keywords to the **actual supplied HomeRemote constructor**. Assert loopback
  `127.0.0.1:8100`, use the actual configured registered music player ID, and
  forward the cryptographically random 32-byte context secret. `PanelAdapter`
  creates one HomeRemote for the server process, not per request. A restart
  regenerates the secret and must invalidate all old media contexts.
* `snapshot(remote, session_digest, csrf)` calls the exact supplied state API and
  projects only the existing flat client fields: `title`, `time`, `paused`,
  `available`, `can_seek`, `mode`, `media_context`, `csrf`, `observed_at`,
  `checked_at`. Normalize timestamps to finite Unix **seconds**, taken from the
  server observations/checks, never from browser time. Check that the supplied
  context binds the session digest, CSRF, mode, current item, and expiry. Do not
  expose tokens, context secrets, upstream URLs, raw provider responses or errors.
* `mutate(remote, session_digest, csrf, *, action, media_context, request_id,
  position_seconds=...)` calls the supplied HomeRemote mutation API. Preserve its
  signed context verification, expiry, mode/item recheck and session binding.
  Reject expired/stale contexts and cross-session/CSRF/mode/item reuse before
  dispatch. Forward only the four validated command fields; omit position for
  non-seek actions. Do not synthesize a fresh context to rescue a stale action.
* `execute(**command)` invokes the exact supplied Media `execute()` API on the
  worker host. Return its `sent`, `rejected`, or `uncertain` status. It must not
  accept URLs, argv, scripts, endpoint overrides or provider switches from a
  request. It must perform the supplied execution-time context/item checks.
* `read_operation(id)` rereads the authoritative registered definition on **each**
  action and returns exactly `adapter.OPERATION` after validating all authoritative
  policy fields. Missing, duplicate, disabled, wrong-identity or changed definitions
  must fail closed. Do not return the constant without reading the registry.
* `approval(request_id)` resolves existing operator authority for that request,
  never a browser-provided approval. Return no approval if unauthorized.
* `write_receipt(receipt)` uses the existing writer, if available. Only operation
  ID, request ID and status are passed. Its failure produces `uncertain`.

Construct `Dispatch(read_operation, approval, write_receipt)` with the default
`execute_home_edge_request` gateway. Construct `PanelAdapter(make_remote,
registered_player_id, dispatch, snapshot, mutate)` once in the existing runtime
initialization, exposed as `runtime.tv`. Wrap `Rejected` and Media's actual typed
validation errors in the existing route's `ControlError`/HTTP rejection convention;
return a generic error, never a traceback or private exception text.

The worker launcher `/usr/local/libexec/skeleton-exo-tv-worker` must be a fixed,
operator-owned executable invoking the pinned installed Python environment with
`-m integrations.exo_tv.worker`. It accepts no arguments. Its private module search
path must be operator-owned, without writable working-directory imports. This is
an operation worker behind `home_edge_exec`, **not** a new executor. The worker
reads at most 8193 bytes and emits only a status JSON object. Prohibit dependency
logging of private content; do not enable debug/HTTP wire logs.

## Guarded private transform

Create a private JSON manifest with these exact keys:

```json
{
  "server_sha256": "64 lowercase hex characters",
  "html_sha256": "64 lowercase hex characters",
  "output_server_sha256": "independently reviewed candidate SHA256",
  "output_html_sha256": "independently reviewed candidate SHA256",
  "GET": {
    "block": "exact complete existing HA GET route bytes decoded as UTF-8",
    "call": "exact runtime.ha state call expression inside that block",
    "token": "actual_token_local_name",
    "csrf": "actual_csrf_local_name"
  },
  "POST": {
    "block": "exact complete existing HA POST route bytes decoded as UTF-8",
    "call": "exact runtime.ha.mutate call expression inside that block",
    "token": "actual_token_local_name",
    "csrf": "actual_csrf_local_name",
    "body": "actual_validated_body_local_name"
  },
  "lifecycle": {
    "before": "unique exact existing initialization anchor",
    "after": "same initialization plus reviewed import and runtime.tv construction"
  }
}
```

The manifest is trusted private install input, never browser input. JSON strings
must preserve newlines/indentation exactly, including CRLF when present. Source
blocks must each contain one route only. They must be complete sibling `if`
blocks; for `elif`, nested dispatch or other shapes first prepare and privately
review a suitable transform revision; do not guess boundaries. A route block must
not swallow unrelated calendars, sessions, lights, controls, or another route.
The original HA block is retained verbatim; its TV clone is inserted immediately
before it, with only the path and one delegate expression replaced. Verify that
locals refer to the **approved** session and parsed, bounded body at the call.
GET delegates to `runtime.tv.state(session_key(token), csrf)`; POST delegates to
`runtime.tv.mutate(session_key(token), csrf, body)` with actual manifest local names.
The approved-session check must dominate the state call. Existing POST origin,
CSRF and body guards must dominate mutation. Textual guard checks are supplemental;
they cannot prove the semantics of unknown private source. Inspect those semantics.

Confirm the existing HTML has exactly
`<script id="exo-tv-panel-client">` and its closing `</script>`. The transform
replaces only its contents; it adds no DOM. Check existing IDs
`exo-tv-play/back/forward/seek/time/status` each resolve uniquely and that seek is
an input whose value is position in seconds. If the private marker differs,
revise/review the transform explicitly; do not search-and-replace guessed DOM.
Confirm the old script exclusively owns these handlers (no duplicate binding).

Build an independent private candidate by applying these specified changes to
private copies. Review the byte diff and calculate candidate output hashes, then
place those hashes in the manifest. Do not accept hashes computed from an
unreviewed transform output as the review. Run:

```sh
python3 -m integrations.exo_tv.transform PRIVATE_MANIFEST PRIVATE_SERVER PRIVATE_HTML NEW_PRIVATE_REVIEW_DIRECTORY
python3 -m py_compile NEW_PRIVATE_REVIEW_DIRECTORY/server.py
```

The output directory must not exist; set `umask 077`. Inputs are read-only to the
transform. Hash/anchor/output mismatches abort. A second run against already
transformed files refuses rather than duplicating routes. Re-running from unchanged
original inputs into a new directory is deterministic. Independently read the
written files, recompute SHA256, inspect the diff again, and check all unrelated
byte ranges against the originals. Extract the written script and run `node
--check` privately. Review the actual flat state response and rejection behavior
with a fake Media instance, without sending playback commands.

## Registration, installation and rollback (operator-only, not run here)

Before **any** registry mutation, lock using the existing registry mechanism and
back up the registry bytes, permissions, owner and hash. Back up server, HTML,
worker/binding files and their metadata. Record whether each path/operation was
absent originally. Read back the backup and compare hashes. Stop on concurrent
changes. Never truncate or replace the registry wholesale.

Register exactly `adapter.OPERATION`: operation `exo_tv_media_execute_v1`, node
`home-edge-01`, argv `[/usr/local/libexec/skeleton-exo-tv-worker]`, lane
`routine_mutation`, run_as `desktop-user`, timeout 15 seconds, operator approval
required. Preserve all unrelated entries. If that ID already exists with the
exact reviewed definition, no-op; if different, stop. Record the full definition
and hash, then independently read it back through the same authoritative reader.
Do not confuse the operation worker argv with gateway transport argv
`/usr/local/bin/home_edge_exec --server`. The dispatcher uses the existing gateway,
passes bounded JSON on stdin, the original request ID, and idempotency key
`exo-tv:<request_id>`. No raw shell, arbitrary URL, or user-selected command.

Only after private review and separate deployment authorization, install the
reviewed artifacts using the existing deployment mechanism, then restart once.
Keep previous versions for rollback. Validate GET/POST session, origin, CSRF,
JSON/body limits, stale/mode/item/duplicate rejection and unrelated controls using
synthetic Media responses. Do not press playback controls as a smoke test.

Rollback under the same lock: disable the new route, restore backed-up server,
HTML, bindings/worker and registry entry only if current hashes still match this
install's recorded hashes; remove only paths/entry that were originally absent.
Preserve concurrent unrelated changes. Independently compare restored hashes,
restart through the existing mechanism and verify original HA routes. Repeating
rollback against already-restored hashes is a no-op; other drift requires review.
Restart invalidates contexts; never replay an uncertain request.

## Known limits and validation

The deployed application's `playpause` route lacks an atomic item guard. Even
with signed short-lived context and a pre-dispatch item recheck, the item can change
between checking and sending the toggle. This residual race cannot be eliminated
by this adapter; an upstream atomic guarded route is required. `sent` means a
command was sent, not playback confirmation. Never automatically retry a toggle
or uncertain operation. YouTube is unavailable; the client disables its actions.

Client freshness compares server `checked_at - observed_at` (0–5 seconds) and
elapsed `performance.now()` since receipt (at most 5 seconds), never iPad wall
clock. Server verification remains authoritative. Title uses `textContent`,
normalizes line separators, and has one fixed-height ellipsized line. State is
refetched after actions; there is no optimistic pause toggle or duplicate retry.

Public focused checks (no full suite, deployment, actual playback, or network):

```sh
python3 -m pytest -q tests/test_exo_tv_panel.py
node tests/test_exo_tv_client.cjs
python3 -m py_compile integrations/exo_tv/adapter.py integrations/exo_tv/transform.py integrations/exo_tv/worker.py tests/test_exo_tv_panel.py
node --check integrations/exo_tv/client.js
```

Private integration is gated on all binding/auth/registry checks above, including
mode switching, stale/cross-session contexts and worker execution-time rechecks.
Synthetic tests verify public adapter behavior; they cannot certify absent private
source, the installed PR inventory or the real deployment.
