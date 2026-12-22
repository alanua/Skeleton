# EXO trusted-device recovery v1

## Result and boundary

This packet supplies a server-side state machine, an ES5/XHR panel fragment,
synthetic tests, and an offline guarded transformer. The actual protected EXO
panel/session source is not present on `main`, so this is not a live pairing,
installation, or security-verification claim. It does not change #5179 alarm
functions, HA/calendar gates, existing sessions, network exposure, or physical
operations.

A displayed pairing challenge proves only that the server generated a pending
challenge. It does not identify an iPad. IP, LAN presence, user agent, MAC,
screen contents, and the challenge itself never authorize recovery. Recovery
requires all of: same origin, server-established TLS, an unexpired revocable
grant in a `Secure; HttpOnly; SameSite=Strict` cookie, a unique unexpired
challenge already bound to that enrollment, atomic one-time consumption, a new
short session, and protected readback.

Safari 9 on plain HTTP cannot protect a durable browser bearer credential.
Consequently `TrustedDeviceStore` refuses durable enrollment and unattended
recovery unless the service origin is HTTPS and the handler confirms a secure
channel. On an existing HTTP LAN deployment, only activity-based rolling
renewal of a currently authenticated session is safe. Reload/reboot can recover
while that session cookie persists. Complete browser-storage loss, invalid or
missing cookies, grant expiry, or revocation fails closed and requires operator
re-enrollment.

## Required private adapter

The operator-approved private integration inserted into the existing server
must keep its current authentication, Origin and CSRF middleware. It must:

1. Construct one durable `TrustedDeviceStore` outside request handlers. Keep
   its SQLite file owner-only and backed up with the protected service state.
2. Store both session ID and grant only in cookies. The grant cookie must be
   `Secure`, `HttpOnly`, `SameSite=Strict`, narrow `Path`, and finite `Max-Age`;
   never serialize it to JS/JSON, a URL, logs, receipts, or public source.
3. Allow `/api/session/renew` only through the existing authenticated session,
   CSRF, same-origin and authorization middleware. A renew response may report
   `pair_required` and the server-generated challenge, but must disclose no
   credential.
4. When creating that challenge, pass the grant cookie to `issue_challenge` so
   the server binds it to the enrolled client before display. Recovery passes
   the displayed value plus the cookie to `recover`; it must never search for
   or approve an arbitrary pending challenge.
5. Set the new short session cookie, then make `/api/session/readback` traverse
   the same protected calendar/HA read authorization gate. Do not call a write
   operation during readback. Preserve every existing HA write gate.
6. Expose enroll/revoke only in the authenticated operator UI. Enrollment
   requires a recent operator reauthentication and an explicit confirmation;
   revoke atomically terminates all sessions for that enrollment. The bounded
   one-time re-enrollment screen must explain the boundary and return to normal
   pairing after success; it must not repeatedly submit or reload.

The panel fragment uses one in-flight request, bounded exponential backoff plus
small jitter, and no reload. It responds to touch, visibility and network
activity. Endpoint names are integration anchors, not authorization bypasses.

## Guarded private staging

Create a private manifest containing exact current source/output paths, SHA-256
hashes, unique anchors, and integration fragment paths:

```json
{
  "panel": {"source":"PRIVATE_PANEL","output":"PRIVATE_PANEL_STAGED","sha256":"64_HEX","anchor":"</body>","integration":"config/exo_trusted_device/panel_recovery.js"},
  "server": {"source":"PRIVATE_SERVER","output":"PRIVATE_SERVER_STAGED","sha256":"64_HEX","anchor":"UNIQUE_ROUTE_ANCHOR","integration":"PRIVATE_REVIEWED_SERVER_ADAPTER.py"}
}
```

Run `python3 scripts/transform_exo_trusted_device.py --manifest PRIVATE_JSON`.
The transformer rejects source drift, duplicate/missing anchors, in-place
writes, extra manifest fields, and partial output. The private server adapter
cannot be safely invented without the actual framework/middleware source; its
review is an installation prerequisite.

## Audit, validation, and rollback

Before installation, privately diff staged files and confirm only two marked
blocks were inserted. Run the existing server/panel syntax tests and synthetic
tests for restart persistence, concurrent recovery, replay, expiry, revoked and
spoofed clients, invalid challenge, origin/CSRF gates, readback, and all current
calendar/HA reads and writes. Verify HTTP refuses enrollment. Use synthetic
tokens only and make no physical calls.

Back up the database and exact served files with owner-only permissions; record
hashes without source contents. Install atomically only after operator review.
Rollback restores both files and the matching database snapshot, removes the
new cookies, and restarts only the affected service. A stolen grant remains
usable until expiry/revocation from a same-origin TLS context; this design does
not provide hardware binding or protect a fully compromised iPad/server.
