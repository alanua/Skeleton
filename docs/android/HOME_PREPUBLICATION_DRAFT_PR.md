# Draft PR: fail-closed Home pre-publication acceptance

Draft only. No merge, deployment, OTA publication or device change is requested.

## Summary

- Add a machine-readable gate/report for exact prior-stable, candidate, distributed APK and backend identities.
- Require all five existing DE-PC comparison reports and the #4928 R01–R28/U01 ledger.
- Reject missing evidence, unexpected changes, failed tests, missing device proof and backend/APK mismatches.
- Preserve #5072 ownership of code repair; this change adds no repair or duplicate release implementation.
- Keep final authority with an operator even after the gate passes.

## Validation

Command: `python3 -m pytest -q tests/test_home_prepublication_acceptance.py`

```text
.........                                                                [100%]
9 passed in 0.24s
```

Schema check: `jsonschema.Draft202012Validator.check_schema(...)` returned `schema valid`.
