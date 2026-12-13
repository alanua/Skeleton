# Home pre-publication acceptance and OTA gate

Status: source-only integration; no deployment or device operation is authorized.

`core/home_prepublication_acceptance.py` is the final evidence admission step before the existing Home release operator may publish an OTA record. It consumes sanitized reports from the already verified DE-PC Git, diffoscope, JADX, Androguard and REA environments; it does not rerun or install those tools. It also consumes the existing #4928 R01–R28/U01 acceptance ledger instead of defining a replacement checklist. Issue #5072 owns code repair; this gate only evaluates its resulting evidence.

The evidence must name the exact prior stable APK, candidate APK, complete relevant backend snapshot and source snapshot by SHA-256. `distributed` is read from the staged release aliases/record in the actual release path, not inferred from public `main` or a filename. Every comparison, regression, test and device report is bound to the same candidate APK and backend. Any missing or stale report, unverified baseline, unexpected change, failed test, missing device proof, or staged APK/backend mismatch returns exit code 2 and `ota_gate: reject`.

Run the gate immediately before the operator-controlled release-record/alias switch:

```bash
python3 core/home_prepublication_acceptance.py private-evidence.json \
  --report private-prepublication-report.json
```

The input contract is `schemas/home_prepublication_acceptance.v1.schema.json`; stdout and `--report` use `skeleton.home.prepublication_report.v1`. A zero exit only produces `ACCEPTED_FOR_OPERATOR_REVIEW`. Every report contains `authorization: none` and `operator_approval_required: true`: it cannot merge, deploy, publish an OTA record, sign or install an APK. The release operator must inspect the retained private reports and separately approve the normal pathway.

Raw APKs, host paths, private endpoints, device details and report contents stay outside the repository. Only hashes, bounded result states and public-safe test output belong in review.
