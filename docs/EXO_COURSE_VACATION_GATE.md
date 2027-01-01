# EXO course-calendar vacation gate v1

## Review result and source provenance

This is a draft, public-safe composition packet with synthetic tests. It does
not edit, install, merge, or deploy the private panel and does not claim live
behavior. The relevant reviewed dependencies are the calendar work from
`d10d4ec3` (`adapters/home_assistant_calendar.py`, blob
`47cd0d77dc58abf6125ef92f48f5e03fcab99eaa`; service blob
`0103aea1be77596e8a6c19ab8fb4589dc6a02261`) and transit work from
`d67dd0c7` (`core/exo_metro_transit.py`, blob
`ee2cbc8b86b2a557ae1af485b7be29e04992574b`). The calendar adapter owns Google entity
registry provenance, recurrence expansion through HA, cancellation filtering,
multi-day/all-day normalization, and Europe/Berlin midnight/DST boundaries.
The transit adapter owns the actual `routes` and independent VBB `departures`.

Issues #5179 and #5182 were inspected before this packet was authored. Their
file sets are independent (desk-alarm controls and protected-session recovery),
so this draft adds new files only and does not overwrite their panel fragments,
authentication, CSRF, Home Assistant, or session state machines. At integration
time rebase all three drafts, retain exactly one existing session middleware,
and run their focused suites together.

`core/exo_course_vacation_gate.py` composes the two existing read models. The
server—not an HTTP parameter—must stamp the selected, authenticated German
course adapter output with source identity `german-course-calendar`. A public
German holidays feed, browser-provided source name, unrelated calendar, stale
result, or unavailable result cannot confirm vacation. Only a fresh projection
for the exact service day containing a non-cancelled event whose NFKC/casefold
title is exactly `Канікули` suppresses the complete `courses` route.
VBB departures and every other route remain present.

Unknown is represented as `vacation: null`, never false. During refresh/failure
the in-process gate retains a last valid positive only for that same service
day; a fresh negative clears it, and day rollover cannot inherit it. The ES5
fragment holds the existing course row until its first protected read, then
updates that row and a fixed status anchor without rebuilding the panel.

## Guarded private review and installation proposal

1. On the authorized private host, identify the exact served HTML and server
   adapter. Record their SHA-256 values and backups without copying contents or
   credentials into this repository. Verify the served HTML has one existing
   `data-route-key="courses"` routine and stable transport-status/body anchors.
2. Verify the configured calendar entity through HA's entity registry is the
   existing German course Google calendar. Bind its fixed entity ID to the
   existing `HomeAssistantCalendarAdapter`; do not accept it from a request and
   do not add another feed or credential. Add `source`, `day`, freshness, and
   availability to its private server-side projection only after that binding.
3. Compose the calendar and transit reads into one protected endpoint,
   `/api/exo/metro/course-routine`. Keep the existing device-session/HA auth and
   CSRF middleware. Return only the gate mapping; no descriptions, attendees,
   locations, account data, credentials, or public-transport holiday signals.
4. Create an owner-only manifest with `source`, different `output`, exact
   `sha256`, the three exact unique anchors, and this repository's JS path. Run:

   ```sh
   python3 scripts/transform_exo_course_vacation_gate.py --manifest PRIVATE.json
   ```

   A mismatch, duplicate anchor, in-place path, or existing duplicate marker
   stops staging. Inspect the private diff: it may add only one compact status
   node and one marked script; it must not replace the panel or route markup.
5. Run the existing private server/panel syntax tests plus the calendar,
   transit, session-recovery, alarm, and focused synthetic suites. Test Berlin
   midnight, New Year, both DST transitions, current/view-next service days,
   fresh positive/negative, failure during refresh, pairing required, stale and
   missing auth, recurrence, cancellation, multi-day events, unrelated source,
   weekend, recovery, other routes, VBB departures, preferences, and layout.
6. Only after explicit operator approval, install staged files by atomic
   same-filesystem rename with original owner/mode. Verify protected endpoint
   401 behavior, authenticated readback, served file hash, session renewal,
   all existing HA controls, other routes/departures, and no row flash across
   two refreshes. This repository task performs none of those live actions.

## Rollback

Disable the new composed route, atomically restore the exact server and panel
backups, restart only the affected service, and verify original hashes and all
protected reads. No calendar, credential, session, HA entity, VBB adapter, or
preference data needs migration, so rollback must not delete or recreate them.

Proposed draft PR title: `Compose EXO German-course vacation gate with transit`.
