# EXO panel Metro/Glass guarded overlay

This is a source-only integration candidate for the existing EXO panel. It is
not a panel replacement, deployment package, runtime reader, or second app. The
private panel source and live rendered response were **not available and were
not validated** in this worktree. Public provenance is `main` at the issue
worktree HEAD, `BOOT_MANIFEST.yaml`, the final #5067 requirements retained in
the public `origin/review/exo-metro-original-20261214` README/reference, and the
Runner task for #5163. Recovered #5162 was not present in the approved checkout;
no readiness claim is based on it.

## Reviewed-input dry run

An authorized reviewer must obtain the exact panel and the server source that
assembles the final HTML through the approved read-only source-intake route.
Do not copy either into this repository, logs, or an external service. Create a
manifest outside the repository from the synthetic manifest shape, with:

- exact SHA-256 for both reviewed files;
- one unique, reviewed settings insertion anchor;
- one unique anchor inside the existing `#theme-toggle` click handler, after
  its `dark` value is determined (this adds persistence without a second theme
  handler);
- one panel script-end anchor;
- one server final-response anchor after every server-injected style block.

The final-response anchor is mandatory because CSS ordering cannot be inferred
from the panel file. Until its position is verified against the actual rendered
response, this overlay is not ready for deployment.

Run only against an explicitly empty isolated staging directory:

```text
mkdir /approved/isolated/exo-overlay-review
python3 scripts/exo_panel_overlay.py \
  --manifest /approved/read-only-intake/exo-overlay-manifest.json \
  --staging-dir /approved/isolated/exo-overlay-review
```

The tool rejects source hash drift, missing or repeated anchors, an unknown
schema, existing overlay markers, symlink sources/staging, unsafe output names,
and non-empty staging. It performs no network access and never discovers or
reads a runtime path on its own. Compare staged candidates byte-for-byte, then
render the staged server candidate in a non-runtime test environment.

## Behavior and boundaries

Metro is the style fallback. Glass changes only presentation: rounded,
translucent (not blurred) cards over a static gradient. Theme and style use
separate validated keys (`exo.panel.theme.v1` and `exo.panel.style.v1`) with
storage-denial fallbacks. Existing DOM rows, widget visibility preferences,
polling, providers, pairing/session/CSRF, and control handlers are untouched.
The existing theme handler remains the only theme click handler. The overlay
does not make any control report success.

The final CSS removes the historical 560 px floor/scaled-canvas behavior below
768 px and uses block/float/table/flex-compatible ES5-era techniques. It has no
Grid, `gap`, CSS variables, live blur, CDN, or network dependency.

## Rollback

For a staged candidate, use a second empty directory and the candidate files as
the two manifest inputs (with their candidate hashes), then run with `--remove`.
The marker remover rejects incomplete pairs; successful output must match both
original reviewed SHA-256 values exactly. For an accepted integration, the
minimal rollback is to remove the four complete marked blocks. No database or
preference migration is required; the two inert localStorage values may remain.

## Acceptance still required

Automated tests use only generic synthetic rows and simulated later server CSS.
They cover all four style/theme combinations, reload, denied storage, one style
listener per load, a single existing theme handler, unchanged provider/control
symbols, mismatch/duplicate guards, byte-exact removal, and no network APIs.
No private events, pairing secrets, accounts, or physical commands are read.

On physical Safari 9, an authorized reviewer must verify 768×1024 portrait,
1024×768 landscape, 360×640 phone, and desktop: no horizontal clipping, blank
gray frame, fixed-canvas scaling, or reordered/missing rows; settings remain
usable; all four appearance combinations restore after reload; calendar/news/
widget preferences and polling survive; and real controls still require their
original verified receipts. Inspect the final response to confirm overlay CSS
is last. Use Web Inspector to confirm one theme click transition and one style
listener per page load.

Dependencies remain separately gated: #5085 weather, #5091 private calendar
latest-ICS direction, #5094 lights, and #5103 TV. Media-domain corrections go
to `alanua/skeleton-media`. This patch does not rebuild or activate adapters.
For private calendar acceptance, verify an authorization decision bound to the
request/session before any response body is emitted; HTTP 200 alone is not
evidence that disclosure is authorized. Missing private source-intake and
authenticated calendar routes must be resolved outside this public patch.
