# EXO Metro calendar (read only)

This module exposes one operator-selected Google calendar through Home Assistant's registered calendar read path. It does not call Google directly, store OAuth material, alter Home Assistant, or change the independent route planner. Deployment and route-planner exception configuration require separate approval.

## Operator setup

In a modern browser, sign in to the local Home Assistant instance as an operator. Add the official Google Calendar integration under **Settings → Devices & services → Add integration**, complete Google's consent screen, and select only the intended owner's calendar. Home Assistant stores and refreshes OAuth; do not paste a token into EXO Metro or the old Safari browser.

Before deployment, record the selected `calendar.*` entity in private server configuration and connect `HomeAssistantCalendarAdapter` to the registered Home Assistant client. The client must expose entity-registry records and the read-only calendar-events operation. The adapter verifies that the selected registry entity belongs to platform `google`, has a config entry, and is enabled and visible. Friendly names are not accepted as provenance.

Mount `build_calendar_router(...)` on the local application and supply its existing device-session verifier. The verifier must validate a server-created, Secure/HttpOnly/SameSite cookie for the requesting device and local peer. Do not mount the endpoint without it, put credentials in JavaScript, or publish a static JSON snapshot. Serve `web/exo-metro` from the authenticated local application; the API itself always returns `Cache-Control: no-store`.

The server requests exact Europe/Berlin day boundaries from Home Assistant. Home Assistant expands recurring instances; the adapter removes cancelled instances, rechecks day overlap, and exposes only title, local start/end, all-day state, and an allowlisted display color. It caches successful reads for 2–5 minutes, marks fallback data stale, and distinguishes an unconfigured calendar from an empty day.

No live setup, OAuth change, deployment, or calendar mutation is performed by repository tests.
