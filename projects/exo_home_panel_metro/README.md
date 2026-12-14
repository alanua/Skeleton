# EXO Home Panel — Metro live-weather stage

This runnable LAN review slice preserves the operator-approved dark Metro HTML
from commit `b456f2a0`. The unmodified source snapshot is
`reference/EXO_Home_Panel_Metro.html`; `index.html` retains its CSS, SVG
structure, 768 × 1024 geometry, typography, alignment, cards, menus and sliders.
Only weather text bindings were added. Dark theme is frozen, demo settings are
disabled, and every non-weather source or physical action says unavailable.

## LAN launch

No packages or provider credentials are required. Configure public city
coordinates in the server process (never commit personal coordinates):

```sh
EXO_LATITUDE=52.52 EXO_LONGITUDE=13.41 \
  python3 projects/exo_home_panel_metro/server.py
```

Open `http://<LAN-IP>:8080/` and keep the port private to the LAN. Optional
`EXO_BIND` and `EXO_PORT` select the listener. The browser receives only
normalized same-origin `/api/weather` JSON; coordinates stay server-side.

The adapter uses a seven-second timeout, ten-minute fresh cache, and explicitly
stale fallback for one hour. It returns timestamp and provenance. Missing fields
remain `null`/“—”. Moon phase is intentionally unavailable because the
provider response does not supply it. Five hourly temperatures appear when
present; the clock remains device-local.

## Validation and acceptance

```sh
python3 -m unittest projects/exo_home_panel_metro/tests/test_panel.py
git diff --check
```

Tests cover valid, missing, malformed and timeout responses, cache/stale
behavior, icon mapping, ES5 syntax, DOM bindings, disabled actions, frozen dark
theme, and equality of the original CSS prefix.

At 768 × 1024 compare the reference and integrated pages: card boundaries,
gutters, typography, menus, sliders and SVG dimensions must match; only truthful
content states may differ. Screenshot tooling is absent in this worktree, so no
fabricated visual-diff receipt is included. Browser/device comparison remains a
deployment-review acceptance step.

Deployable files: `index.html`, `app.js`, `server.py`. Review evidence:
`reference/`, this README and `tests/test_panel.py`. No native, firewall,
runtime deployment, physical executor or public ingress changes are included.
