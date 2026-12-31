# Runner focused validation policy

The Runner selects validation from the actual `base...head` changed paths. Issue
text may request a final full integration gate, but cannot supply commands or
downgrade the selected policy. Empty, unsafe, shared, dependency, security, and
unclassified deltas use `full_pytest`.

For a narrow EXO five-button panel change, the representative delta is two panel
assets plus one affected JS test. The selected work is one focused `node --test`,
one `node --check` per changed JavaScript file, and `git diff --check`: four
processes and no full pytest collection. A representative runner/core change is
one full pytest process (plus any explicitly requested final integration gate).
The receipt reports actual command/pass counts and elapsed milliseconds so the
operator can compare measured runs rather than relying on estimates.

Documentation-only deltas run `git diff --check`. Focused EXO selection requires
an EXO identity, a panel/preset/transform path, only allowlisted asset extensions,
and at least one affected allowlisted pytest or JS test. Shared runner/core/auth/
backend/schema/config paths and dependency manifests always fall back to full.

## Rollout and rollback

1. Deploy the runner code without changing live runner environment or model
   configuration. Submit synthetic docs, EXO panel, and core PRs and confirm the
   reported profile, changed scope, head/base, counts, duration, and policy
   receipt before enabling normal queue traffic.
2. Confirm an altered head, base, allowed-file set, profile receipt, missing test,
   and command-like path are rejected or fall back to full. Confirm a same-bound
   focused receipt is reusable and a full-profile receipt requires independent
   evidence.
3. Enable the policy for the validation continuation route. Keep the explicit
   `full_pytest` final integration/release gate available throughout rollout.
4. To roll back, revert this policy change and restart the runner service using
   the existing operator-controlled release procedure. Do not edit live config,
   merge, or deploy from a task worker. While rollback is pending, request
   `full_pytest`; the fail-closed classifier already sends unknown deltas there.
