# EXO offline comparative harness (#5174)

This test-only fixture compares the immutable ES5 layout/state artifacts from
#5169/#5173 (A) with actual Knockout 3.5.3 observables and the PureCSS 3.1.0
responsive grid (B). It uses synthetic data only. It does not import production
configuration, contact a device, alter a runtime, or permit network access in a
test. The test pages have no CDN fallback.

## Baseline provenance and verification

The requested baseline JSON rows were not included in the Runner payload and
are not on `main`. `baseline-manifest.json` therefore records the nearest prior
artifacts available as immutable local Git objects. This limitation must be
reconciled against the intended #5172 rows before adoption. Preparation reads
each object with `git show`, runs its exact bytes through `git hash-object
--stdin`, checks the recorded blob ID, and writes only beneath ignored
`generated/baseline/`. It never edits the baseline or production paths. The
Node regression tests the state object directly without extracting it.

## Reproducible preparation (the only network-capable step)

The following explicit preparation may contact only the official npm registry;
npm verifies registry `dist.integrity` for pinned tarballs, and lifecycle
scripts remain disabled:

```sh
cd tests/exo_comparison
npm install --ignore-scripts --no-save --registry=https://registry.npmjs.org \
  knockout@3.5.3 purecss@3.1.0 @playwright/test@1.57.0
npm run prepare:assets
```

For independently acquired and integrity-reviewed assets, do not run npm:

```sh
KNOCKOUT_JS=/approved/knockout-3.5.3.js \
PURECSS_CSS=/approved/pure-3.1.0.min.css \
PURECSS_GRID_CSS=/approved/pure-grids-responsive-3.1.0.min.css \
  node prepare-assets.cjs
```

The script validates embedded version banners and records SHA-256 values in
`generated/asset-receipt.json`. Those checks do not replace npm SRI validation;
retain npm metadata and tarball receipts as review evidence. No library is
fabricated when input is absent.

If policy permits the official Playwright Chromium download, keep it in a
temporary user cache (not a host/system installation):

```sh
EXO_BROWSER_CACHE="$(mktemp -d)"
PLAYWRIGHT_BROWSERS_PATH="$EXO_BROWSER_CACHE" \
  npx --no-install playwright install chromium
PLAYWRIGHT_BROWSERS_PATH="$EXO_BROWSER_CACHE" npm run browser
```

Alternatively set `PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH` to an approved local
test browser. Do not install system dependencies or change host permissions.

## Tests and outputs

```sh
npm test
npm run browser
```

`npm test` requires only Node and local Git objects. It always runs the baseline
rapid-release regression: release 30, release 80 before the first response,
assert actual sends `[30, 80]`, inspect the intermediate pending frame, fail
offline, recover, and reject duplicate sends. The browser command writes
`results/comparison.json`. Missing assets/browser produce explicit `SKIPPED`
output and no measurements; missing inputs are never reported as a pass.

The browser matrix covers 360x640, 390x844, 430x932, 768x1024, 1024x768, and
1440x900. It records initial/update elapsed costs (coarse observations, not a
benchmark), per-card box shifts above 1 CSS px, sibling rectangle collisions,
horizontal overflow, range-node identity, visible slider value, actual sends
and frames, delayed readback, duplicate behavior, and offline recovery. HTTP(S)
requests and service workers are blocked in every context.

## Interpretation and acceptance boundary

- **Known baseline failure:** the earlier #5169 single-pending implementation
  dropped a second release. The pinned #5173 blob is its regression fix; the
  intended #5172 baseline rows remain unavailable and unknown.
- **Skipped here:** geometry, collision, identity, snapping and cost checks are
  skipped unless the result says `MEASURED` and has all 12 matrix rows.
- **Physical acceptance:** Safari 9 rendering, touch interaction, authenticated
  sessions, real device latency/readback and existing providers require
  separately authorized manual acceptance. This harness sends no device command.
- **Adoption:** undecided. Reconcile baseline rows, obtain complete measurements
  without collisions/overflow/shifts/snap-back/duplicates, review costs, and
  complete physical acceptance before any adoption or deployment decision.
