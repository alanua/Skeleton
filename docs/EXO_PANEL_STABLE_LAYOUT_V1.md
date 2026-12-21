# EXO panel stable layout/state migration v1

This is a public-safe, source-only migration candidate for the existing EXO
panel. It is not a replacement panel, deployment bundle, or claim that the
household panel is fixed. Exact private panel/server source was unavailable in
this worktree. The checked-in HTML is synthetic and contains no household
configuration, account, event, device identifier, or credential.

## Boundaries

The framework has three deliberately small boundaries:

1. `exo-stable-v1.css` owns responsive geometry only. It has a 16 px readable
   baseline, common panel/card insets, 44 px controls, explicit flex/block/table
   geometry, and no Grid, scale transform, content measurement, or ellipsis.
   Weather is a current-observation zone plus a details zone. Its five hourly
   and five metric cells use table semantics on wide screens and independent
   wrapping flex cells below 768 px; table rows are never flexed while table
   layout is active.
2. `exo-state-v1.js` owns a single widget's retained nodes and state. Setters
   compare before writing. Sequence checks reject stale data. During a slider
   interaction, readback can update other state but cannot overwrite the local
   value. Release produces one pending token; only that token can resolve it,
   and success displays the returned applied value rather than the request.
3. `exo-adapter-v1.js` owns the boundary to an existing authenticated request
   function. It passes the existing session and CSRF values, retries reads at
   most twice, rejects out-of-order reads per endpoint, and contains no timer,
   credential discovery, physical-device fallback, or fake success path.

The adapter does not replace provider URLs or handlers. Weather, calendar,
transit, news, four light rows and their effects, TV, and printer remain owned
by the existing panel. The synthetic fixture names these contracts solely so
regression tests can prove the migration does not remove them. Widget order and
visibility are not changed.

## Approved private-source intake and dry run

An authorized reviewer must obtain the exact current panel source and the
server source that assembles the final HTML through the approved private,
read-only intake. Never copy those files, their hashes, rendered output, or
screenshots into this public repository or task logs. Starting from the
synthetic manifest shape, create a manifest outside the repository containing:

- SHA-256 of each exact reviewed input;
- a unique anchor immediately after the existing panel's final script, after
  all existing widget/provider/control handlers;
- a unique server anchor after every final-response CSS injection;
- isolated output names and reviewed fragment paths.

Before staging, map the actual DOM to the v1 classes and verify the source
already retains the required live nodes. The synthetic class names are not
evidence that production has those anchors. The transform deliberately fails
on a missing/repeated anchor, hash drift, existing marker, unsafe output name,
symlink, or non-empty staging directory.

Run against an explicitly empty, isolated directory:

```text
python3 scripts/exo_panel_stable_migration.py \
  --manifest /approved/read-only-intake/exo-stable-manifest.json \
  --staging-dir /approved/isolated/exo-stable-review
```

Serve only the staged candidates in a non-runtime test environment. Confirm
the final rendered response places `data-exo-layout="v1"` after all legacy and
server-injected CSS. Do not deploy, restart a service, expose a port, or issue
physical commands during this review.

## Exact supersession inventory required before acceptance

The private-source reviewer must record file/line and byte-exact anchors for
each item below. No production supersession is asserted by this public patch:

- iterative global scale/measure/recenter code and its resize/poll/click calls;
- fixed minimum canvas widths and competing late layout CSS;
- mixed `display:flex` weather table rows and fixed table sizing;
- container `innerHTML`/replacement renders and duplicate event registration;
- poll-time global renders, slider readback snap-back, unsequenced responses,
  and rapid stale-only full-render timers;
- blanket subtree `MutationObserver` layout triggers.

Remove only those verified rules/calls in the staged candidate. Preserve the
original session/CSRF/revision checks, independent device readback, provider
selection, effect options, four light rows, TV controls/state, printer hooks,
calendar/news settings, and widget visibility/order. If any mapping is
ambiguous, stop: changing the public fixture or guessing an anchor is not an
acceptable substitute.

The earlier appearance work referenced as #5165 is not merged into `main`.
This framework neither imports nor requires it. If that overlay is later
accepted, its theme/style presentation must load after this geometry contract,
must not restore a minimum-width or scaled canvas, and must remain a visual
layer only. Metro remains the fallback; Glass must not alter card geometry.

## Deterministic acceptance matrix

The checked-in Node test runs 31 poll cycles for weather/calendar/transit/news
while exercising slider drag, stale readback, release, pending, applied-value
confirmation, failure, offline/online text, and root-node identity. Static
tests guard five hourly cells, five metrics, all four light rows/effect menus,
ES5 syntax, injection order, and byte-exact rollback.

Browser geometry must additionally run at `360x640`, `390x844`, `430x932`,
`768x1024`, `1024x768`, and a desktop viewport, in Metro light/dark and—only
when installed—Glass light/dark. For every routine update capture each visible
card's x/y/width/height before and after, failing at more than 1 CSS px. Assert
no horizontal document overflow, clipped card/control, overlapping hourly or
metric rectangles, global transform, node replacement, duplicate handler, or
slider thumb snap-back. Phones may scroll vertically. Capture public-safe
synthetic screenshots only.

No browser engine is installed in this issue environment, so browser geometry
and screenshot receipts are **pending**, not emulated. Physical Safari 9
acceptance is separately pending for the same viewports, long localized wind
units, negative temperature, sunrise/sunset, menu use, touch targets, scroll
preservation, all existing data sources, authenticated sessions, and real
readback. Physical controls must not be exercised by automated tests.

## Rollback and release gate

For rollback, point a manifest with updated candidate hashes at the two staged
outputs, choose a second empty directory, and run with `--remove`. Complete
markers are removed byte-for-byte; malformed pairs fail closed. Verify the
rolled-back hashes equal the two original approved intake hashes.

Deployment remains blocked until all of these are recorded privately:

- exact served source equals the reviewed input hashes;
- exact supersession inventory and DOM mapping are approved;
- final-response stylesheet order is observed in the rendered response;
- automated browser geometry and synthetic screenshots pass;
- physical Safari 9 and authenticated live-source tests pass;
- rollback output matches original hashes.

Only after those gates may an operator follow the separate deployment process.
This repository change performs no deployment and modifies no production file.
