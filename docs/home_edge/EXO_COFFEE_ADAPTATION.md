# EXO Coffee adaptation research

Status: implementation-ready source specification; no runtime, APK, or device
operation is authorized. REA remains `BLOCKED_REA`; see
`EXO_COFFEE_REA.md`.

## Pinned inputs and audit scope

The immediate Skeleton source candidate is the complete public source tree from
issue #5100 at commit `e7f41e13b0950139a8fc281d8371eed8f91baa27`, tree
`02771ac4872134dccc515adb0b2e3e81bbef7656`. It is one commit above the current
base and is not merged into `main`; this document treats it as research input,
not production canon.

The external comparative reference is Coffee Log v1.1.0 at
`adrian-2414745/coffee-log` commit
`15e80efeab4f0722336756f1f8a6e9fb158c6139`. Public F-Droid evidence describes
an offline, permission-free journal with coffee-indexed brew history, ratio
calculation, favorites, JSON import/export, and light/dark themes. Because the
source archive was not available through the authorized shell route, no
file-level or algorithm claim below is attributed to that external repository.
Its GPL-3.0-only code must not be copied into Skeleton without a separate
license decision. The specification below is independently derived from the
fully audited Skeleton #5100 sources and public behavior descriptions.

## Reproducible Skeleton source inventory

SHA-256 is over `git show e7f41e13:PATH` output.

| Path | Role | SHA-256 |
|---|---|---|
| `android/home/app/src/main/java/com/skeleton/home/CoffeeModels.kt` | Domain records, normalization, ratio | `44c52dda85b3d7c204878163efcba502be3097bfa233219804b9e69a8d0c0930` |
| `android/home/app/src/main/java/com/skeleton/home/CoffeeStore.kt` | Private `SharedPreferences` JSON persistence and CRUD | `3b9085e441aeb743fa2121030b8c9e22263ab7e13d243906d596edfbef279184` |
| `android/home/app/src/main/java/com/skeleton/home/CoffeeScreen.kt` | Compose list/editor UI | `f4239e88cfcf96b560e67fec9652f72c53d6d1b5adfb4d3dd4221d790a755fde` |
| `android/home/app/src/main/java/com/skeleton/home/MainActivity.kt` | Appended operator/family navigation integration | `c0a834f2f07efd637ddc04a536664d933245fdd2e30932d4d657b5c8a2f8b6dc` |
| `android/home/app/src/test/java/com/skeleton/home/CoffeeModelsTest.kt` | Ratio and normalization unit evidence | `c439a74609df3a05d084d90126f0182b4d1bb37099f9b7e4e1f3c08bb0852ea0` |
| `android/home/app/src/test/java/com/skeleton/home/CoffeeStoreTest.kt` | JSON round-trip and corrupt-input behavior | `632a1125f66f7377f59cf81d058dd23a8db5c9e97de0a04556bda43f8b0a1625` |
| `tests/android/test_home_coffee_tab_contract.py` | Navigation, bounds, local-only, and CRUD source contract | `c0dcf049d674d53e07cacf46047df7b3cc7cb61b3a95234a4e580d832557f034` |
| `docs/home_edge/EXO_COFFEE.md` | #5100 scope/safety description | `029d310631961ce542292d24e33dcc2d8753721311d6351fc2836c2f828f1476` |

Reproduce any entry with:

```bash
git show e7f41e13:android/home/app/src/main/java/com/skeleton/home/CoffeeModels.kt | sha256sum
git show e7f41e13:android/home/app/src/test/java/com/skeleton/home/CoffeeModelsTest.kt | sha256sum
git diff --name-status 20f83462..e7f41e13
```

## Architecture and data flow

```text
MainActivity navigation
        |
        v
CoffeeScreen -- user edits --> CoffeeBean / CoffeeRecipe
        |                           |
        |                           v
        +--------------------> normalized()
                                    |
                                    v
                              CoffeeStore.save
                                    |
                                    v
                    private SharedPreferences JSON v1
```

The boundary is deliberately local. `CoffeeScreen` receives only `onMenu`; it
does not receive `HomeApi`. `CoffeeStore` uses application-private
`SharedPreferences` named `coffee_library_v1`. There is no URL, API POST,
appliance command, credential, permission, timer service, or Home Edge call.
Existing tabs retain their indices; Coffee is appended at operator index 4 and
family index 3.

### Audited algorithms

- Ratio is `waterGrams / coffeeGrams` when coffee mass is positive, otherwise
  zero; display uses one decimal and a `1:x` prefix with `Locale.US`.
- Every save normalizes before serialization. IDs/names and descriptive fields
  are trimmed and length-bounded; bean IDs and recipe IDs are deduplicated by
  first occurrence.
- Limits are 100 beans, 100 recipes, and 20 nonblank steps. Coffee mass clamps
  to 0.1–250 g, water to 1–5000 g, and temperature to 0–100 °C.
- Referential repair constructs the surviving bean-ID set and clears a recipe's
  `beanId` when its target is absent. Deleting a bean performs the same cleanup
  before saving; it never deletes the recipe.
- Upsert prepends the new record and removes an older record with the same ID.
  Deletes filter by exact ID.
- Decode uses optional JSON fields and converts any malformed document to an
  empty library. `load()` normalizes again, so persisted input never bypasses
  bounds.

### Gaps found in #5100

The candidate is a useful offline v1, but the next slice must address these
specific gaps instead of widening into appliance control:

1. `SharedPreferences.Editor.apply()` is asynchronous and returns no durable
   success/failure signal; UI state is updated as though persistence succeeded.
2. Decode does not require `version == 1`; future or malformed versions can be
   interpreted as v1.
3. A syntactically valid but partially malformed array silently drops/zeros
   fields through `opt*`, then normalization may turn bad numeric values into
   minimums. Import needs row-level validation and an explicit rejection
   report.
4. Creation time is stored but ordering is insertion/upsert order only. There
   is no brew-attempt history, favorite selection, rating, duration, export, or
   import.
5. Recipe editing exposes only the first two beans as chips, which is not a
   complete selector once the library grows.
6. Tests cover pure model/store behavior and source strings, but not process
   restart durability, migration, atomic import, Compose interaction, or
   accessibility.

## Next code slice: brew attempts and safe portable backup

Keep this slice entirely offline and source-only. Do not add timers,
notifications, networking, sensors, smart scales, BLE, machine control, Home
Edge actions, or APK publication.

### Data contract

Add an immutable `CoffeeBrewAttempt` with:

```text
id: nonblank UUID string
recipeId: nullable existing recipe ID
beanId: nullable existing bean ID
brewedAtEpochMs: positive Long
coffeeGrams: Double in 0.1..250
waterGrams: Double in 1..5000
waterTemperatureC: nullable Int in 0..100
durationSeconds: nullable Int in 1..7200
grind: trimmed, max 80
rating: nullable Int in 1..5
favorite: Boolean
notes: trimmed, max 500
```

Extend `CoffeeLibrary` with `attempts`, bounded to 1,000 records. Storage
schema becomes version 2. Migration `v1 -> v2` preserves beans and recipes and
adds an empty attempt list. Unknown versions fail closed with a typed result;
they must not be overwritten merely by opening the tab.

Referential policy mirrors existing behavior: deleting a bean or recipe clears
the corresponding link in attempts but preserves the historical measurements.
Sort displayed history by `(brewedAtEpochMs DESC, id ASC)` for deterministic
ties. Ratio remains water divided by coffee and is computed, never persisted.

### Persistence contract

Replace fire-and-forget UI assumptions with a store result:

```text
sealed result: Success(library) | Rejected(reason) | IoFailure
```

Writes serialize normalized v2 JSON, use a synchronous durability point off
the main thread, and update Compose state only on `Success`. Import parses into
a separate candidate, rejects duplicate IDs, invalid required fields, unknown
versions, more than the stated bounds, and dangling links not repairable under
the policy, then performs one replacement write. Never merge incrementally.

Export uses Android's Storage Access Framework to a user-selected document and
contains no filesystem path or broad storage permission. The canonical JSON is
UTF-8, ends with one newline, uses stable key order, and includes
`schema: skeleton.exo_coffee.library.v2` plus `version: 2`. Display an export
SHA-256 after success so a backup can be verified without exposing its content.

### UI contract

- Add `History` beside Recipes and Beans, with empty/loading/error/ready states.
- Provide full searchable bean and recipe selectors; do not truncate to two.
- Create/edit/delete attempts and toggle favorite locally.
- Show ratio, date, optional duration/rating, and linked names; preserve useful
  history when links are later removed.
- Keep Coffee appended to existing Home navigation and keep `CoffeeScreen`
  free of `HomeApi` and any physical-control dependency.

### Acceptance tests

1. v1 fixture migrates exactly once to v2 without changing beans/recipes.
2. Unknown version and corrupt JSON return typed rejection and do not overwrite
   original bytes.
3. Attempt normalization enforces every range/length/count bound.
4. Bean/recipe deletion clears links while preserving attempts.
5. History order is deterministic for equal timestamps.
6. Ratio examples include 15/250 -> `1:16.7`, zero/invalid inputs, and locale
   independence.
7. Export followed by import round-trips the normalized library byte-for-byte;
   SHA-256 is stable.
8. Over-limit, duplicate-ID, partially invalid, and truncated imports are
   rejected atomically.
9. Simulated write failure leaves prior durable data and UI state unchanged.
10. Source contract proves no `HomeApi`, URL, network permission, BLE, appliance
    command, or background timer was introduced.
11. Compose test covers creating an attempt, finding any of 100 beans, process
    recreation, and accessible labels/touch targets.

After implementation, bind unit/UI reports to the exact source snapshot and
candidate APK hashes. If release review is requested later, #4939/#5073 report
admission remains applicable; it must not be represented as tool execution.
