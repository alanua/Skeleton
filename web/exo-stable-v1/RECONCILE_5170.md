# Reconciliation with draft #5170

This draft is a replacement for the retained-slider state implementation in #5170, not an additive variant.

When reconciling, keep exactly one `web/exo-stable-v1/exo-state-v1.js`: use this draft's file and its standalone regression test, `tests/js/exo_retained_slider_latest_release.test.js`. Drop the corresponding state-file and retained-slider test changes from #5170 before merging. Do not combine the two state machines or retain an alternative dashboard/module path. Re-run the standalone test and the repository test suite after the surviving change is rebased onto the baseline that introduced `exo-stable-v1`.

The focused test is expected to fail against the old implementation at the assertion that the queued value `80` is sent after the `40` response. Run it with:

```sh
node tests/js/exo_retained_slider_latest_release.test.js
```
