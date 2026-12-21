# Draft PR review: EXO offline comparison harness v2

## Review outcome

**Adoption remains undecided.** This draft adds an isolated, reproducible test
harness; it does not change the EXO panel or claim browser/physical acceptance.
The candidate is Knockout 3.5.3 plus PureCSS 3.1.0 grid-only, with real retained
range inputs and observables. Both sides use synthetic four-device and long
localized-weather data. Tests make no runtime network requests.

The Node gate covers the #5173 rapid-release sequence (30, then 80 before the
first response), actual sends, pending intermediate render, offline failure,
recovery, and duplicate-send count. Browser evidence, when available, covers 12
implementation/viewport combinations and records raw results.

## Evidence status at draft time

| Evidence | Status | Acceptance meaning |
|---|---|---|
| Git blob verification | runnable offline | Must match all three recorded IDs |
| Baseline Node regression | runnable offline | Required; not browser evidence |
| Knockout/Pure validation | conditional on prepared assets | Missing assets are explicit |
| Browser geometry/collision/cost matrix | skipped until browser/assets exist | Must have 12 measured rows |
| Intended #5172 row reconciliation | pending: rows absent from payload | Blocks baseline equivalence claim |
| Physical Safari/device/provider checks | pending, separately authorized | Blocks adoption/deployment |

The prior #5169 state logic is a known baseline failure because it can drop a
new release while one is pending. The selected immutable #5173 state blob fixes
that regression, but it is not represented as the missing #5172 payload. Exact
commands, asset preparation, local-input fallback, network boundary and result
interpretation are in `tests/exo_comparison/README.md`.

No production file, live device, household data, credential, service, host
configuration, or infrastructure is in scope. This draft neither merges nor
deploys anything.
