# EXO Metro panel v0.6.0 private-stage candidate

This is one source-only candidate, not a deployment claim. The actual served private panel, server source, registry entity IDs, protected route anchors, browser, and Home Assistant runtime are unavailable in this public-safe worktree. No demo UI substitutes for them. The deterministic composer therefore refuses to emit a stage until an operator supplies the approved private inputs and exact mapping file.

## Included source and decisions

`releases/exo-panel-v0.6.0/release-manifest.json` pins the five validated source heads and asset hashes. Composition is strictly stable state, alarm/Modes, HTTP session renewal, vacation gate, then the three-part `0.6.0` marker. The original layout is retained: the only geometry change is the fourth preset button after the exact third-button anchor. Metro/Glass and printer adapters are not included because no validated compatibility evidence or required change exists.

The #5184 durable grant/recovery path is deliberately not activated on the confirmed HTTP deployment. Only an already authenticated session can call the existing same-origin renewal route. The calendar client calls the existing authenticated same-origin normalized German occurrence read route. The server artifact is byte-preserved; the three exact protected route anchors are validated, but this package does not invent a framework binding.

The HA proposal is a list for the existing `automation: !include automations.yaml` configuration. It does not assume packages. Both the alarm helper and desk light must be registry-confirmed. The composer substitutes the confirmed label into initial HTML and the polling script, uses the mapped control paths, and fails closed on placeholder entities, an unsupported include shape, duplicate anchors, or hash drift.

## Exact private staging procedure

1. Copy `private-mappings.example.json` outside the repository and replace every placeholder with reviewed values. Do not put credentials, cookies, calendar data, or secret headers in it.
2. Record SHA-256 for the exact currently served private panel and server source. Capture complete, unique anchors from those same bytes. Confirm the three server anchors are inside routes that already enforce the normal session/origin/CSRF policy as appropriate.
3. Run without production paths:

   `python3 scripts/compose_exo_panel_v060.py --mappings /private/review/exo-v060.json --panel /private/intake/panel.html --server /private/intake/server.source --output /private/stage/exo-v060`

4. Review `composition-receipt.json` and intermediate hashes. Diff `panel.html` and `server.source` against intake. Confirm the server file is byte-identical, exactly four preset buttons remain stable, and there is one footer whose initial label and polling updater both say `Metro v0.6.0`.
5. Append `ha-automations.yaml` to a copy of the existing automation include, run the installed HA configuration checker, and verify the mapped helper/light in HA developer tools. Do not restart or install from this task.
6. In the actual legacy Safari 9 panel, verify calendar, transport, lights, session renewal, presets, Modes, alarm independent readback, holiday service-day boundaries (Berlin DST and year rollover), no route flash/stale optimistic state, and preserved Metro/Glass/printer behavior. Check unauthenticated public routes and logs contain no calendar occurrences, registry values, session material, or other protected data.
7. The live-release gate is satisfied only after those browser/HA checks and authenticated route evidence are attached. Until then, keep the candidate in private staging.

Rollback before installation is `python3 scripts/compose_exo_panel_v060.py --mappings /private/review/exo-v060.json --panel /private/intake/panel.html --server /private/intake/server.source --output /private/stage/exo-v060 --rollback`. It removes only a directory bearing this composer's receipt. Installation and production rollback remain the private operator's existing atomic backup procedure.

## Evidence and remaining blocker

Synthetic regression tests cover deterministic ordering, intermediate hashes, four buttons, readback semantics, session renewal without durable grants, course suppression, weekday service, exact entities, version uniqueness, refusal idempotency, and bounded rollback. Existing source tests cover Berlin holiday boundaries and concurrent state behavior. They are not integrated runtime proof.

The missing deploy blocker is the reviewed private mapping/intake plus live evidence that the actual protected server routes bind the existing alarm adapter, normalized calendar source, and session renew handler. The composer explicitly validates their anchors but cannot safely create framework-specific bindings from public source alone.
