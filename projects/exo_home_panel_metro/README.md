# EXO Home Panel — Metro weather and verified-news stage

This runnable LAN review slice preserves the operator-approved dark Metro HTML
from commit `b456f2a0`. The unmodified source snapshot is
`reference/EXO_Home_Panel_Metro.html`; `index.html` retains its CSS, SVG
structure, 768 × 1024 geometry, typography, alignment, cards, menus and sliders.
Only live text bindings were added. Dark theme is frozen, demo settings are
disabled, and every non-weather/news source or physical action says unavailable.

## LAN launch

No packages or provider credentials are required. Configure public city
coordinates in the server process (never commit personal coordinates):

```sh
EXO_LATITUDE=52.52 EXO_LONGITUDE=13.41 \
  python3 projects/exo_home_panel_metro/server.py
```

Open `http://<LAN-IP>:8080/` and keep the port private to the LAN. Optional
`EXO_BIND` and `EXO_PORT` select the listener. The browser receives only
normalized same-origin `/api/weather` and `/api/news` JSON; coordinates and all
cross-origin requests stay server-side.

The adapter uses a seven-second timeout, ten-minute fresh cache, and explicitly
stale fallback for one hour. It returns timestamp and provenance. Missing fields
remain `null`/“—”. Moon phase is intentionally unavailable because the
provider response does not supply it. Five hourly temperatures appear when
present; the clock remains device-local.

The news adapter contains exactly the seven operator-selected feeds from
Українська правда, DW, LIGA.net, LIGA.Tech, DW Science, WIRED and
РБК-Україна. It accepts RSS 2.0 and RSS 1.0/RDF, rejects DTD/entity payloads,
and limits each response to 1 MiB, 40 parsed items and a seven-second timeout.
Each feed has its own ten-minute cache; its last valid value remains available
and is explicitly marked stale when refresh fails. Failures are isolated and
reported as partial results. The endpoint accepts one of five categories:
`/api/news?category=Технології`; the tile rotates across all five and shows at
most three deduplicated headlines with source, short description, original
link, normalized UTC timestamp and freshness.

DW and WIRED text remains clearly labelled as original English by default. An
optional server-side translation service can be configured with
`EXO_TRANSLATION_ADAPTER_URL`. It receives a small JSON POST and must return
JSON `{"title":"…","description":"…"}`. The Ukrainian result is used only
when a non-empty translated title is returned; timeout, error or malformed
output preserves and labels the original English. No translation credential or
provider request is exposed to the browser.

## Validation and acceptance

```sh
python3 -m unittest projects/exo_home_panel_metro/tests/test_panel.py
git diff --check
```

Tests cover all seven feed configurations, RSS/RDF namespaces, duplicate and
canonical links, malformed/oversized XML, timeout isolation, per-feed cache and
stale behavior, category selection, truthful translation fallback, weather
normalization, ES5 syntax, same-origin DOM bindings, disabled actions, frozen
dark theme, and equality of the original CSS prefix.

At 768 × 1024 compare the reference and integrated pages: card boundaries,
gutters, typography, menus, sliders and SVG dimensions must match; only truthful
content states may differ. Screenshot tooling is absent in this worktree, so no
fabricated visual-diff receipt is included. Browser/device comparison remains a
deployment-review acceptance step.

Deployable files: `index.html`, `app.js`, `server.py`. Review evidence:
`reference/`, this README and `tests/test_panel.py`. No native, firewall,
runtime deployment, physical executor or public ingress changes are included.
