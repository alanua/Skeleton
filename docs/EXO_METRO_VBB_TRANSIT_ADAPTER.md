# EXO Metro VBB transit adapter

`core/exo_metro_transit.py` is the server-side, read-only transport boundary for
the existing EXO Metro panel. It does not replace or rewrite the frontend. A
host can bind `TransitAdapter.handle_same_origin()` at
`/panel-data/transit.json`; no credential or private routing data is sent to the
browser.

The adapter first calls an injected Home Assistant reader when private runtime
configuration names `ha_read_path`. If that registered read model returns no
data, it uses the public, unauthenticated `https://v6.vbb.transport.rest` API:
`/locations` for configured stop queries, `/stops/:id/departures` for the stop
board, and `/journeys` for arrival-window routes. Requests have a four-second
default timeout and a two-megabyte response limit. Results are cached for 60
seconds; a failed refresh may serve the last result only when explicitly marked
`cache.stale`, with distinct `observedAt` and `servedAt` timestamps.

## Private runtime contract

Supply a mapping from the private host. It must contain `origin` (`stop_id` or
`stop_query`), `home_walk` (`minutes` and a display `label`), one or more
`destinations` (`key`, `label`, stop, and `arrival_windows` in `HH:MM`),
`calendar.weekdays`, `calendar.exceptions` (ISO date to boolean), and
`prefer_tram`. `ha_read_path` is optional. This repository intentionally has no
route example, destination name, household schedule, or calendar default.

Incomplete configuration fails closed. Departures and door-to-door routes are
separate arrays. Cancelled and past services are removed; planned and realtime
timings remain distinguishable. Delay, actual/planned platform, independently
renderable walk legs, real transfer gaps, product grouping, and colored badge
metadata are retained. The projection includes VBB attribution and never
claims availability when neither a current nor a marked-stale reading exists.

The legacy ES5 panel should update the existing transport list in place from
this same-origin response and preserve scroll/focus position. That frontend
integration belongs with the coordinated Metro UI change, not this adapter.

Validation:

```sh
python3 -m unittest tests/test_exo_metro_transit.py
git diff --check
```
