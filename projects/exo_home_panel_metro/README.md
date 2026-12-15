# EXO Home Panel — Metro TV transport

This source reconciles the approved portrait Metro preview with an authenticated,
same-origin TV transport facade. The browser only calls `/api/exo/metro/tv/state`
and `/api/exo/metro/tv/operations`; it never contacts MPV, IR, or a device.

The host must mount `ExoMetroTvController` behind its current authorized panel
cookie, supply the current CSRF token and exact request origin through
`PanelAuthority`, and inject its existing signed Media gateway. The controller
uses only the canonical `home_edge_tv` status, remote status, remote control and
seek endpoints. It never changes mode/source or starts media.

Operations are exactly `playpause`, `back`, `forward`, and bounded `seek`.
Every mutation requires operator approval, a fresh signed opaque media context,
mode/item continuity, a unique request ID, and independent status readback.

## Safe deployment and rollback

Deployment is not part of this change. After explicit operator approval, mount
the two routes in the already-authenticated panel process and replace static
assets in place without restarting or clearing its session store. Canary the
state GET first, then enable POST. Roll back by unmounting the two routes and
restoring the prior static assets; do not restart the session service. Runtime
gateway binding remains a deployment responsibility and must fail closed if the
registered signer is unavailable.

Validation is synthetic and performs no live playback action:

```sh
pytest -q tests/test_exo_metro_tv.py projects/exo_home_panel_metro/tests/test_panel.py
git diff --check
```
