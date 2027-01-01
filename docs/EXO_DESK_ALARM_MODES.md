# EXO Desk Alarm and Modes v1

## Delivery boundary

This is a public-safe source packet, synthetic tests, and a bounded private
installation runbook. It does not contain the existing private panel source,
credentials, host data, or a live HA adapter. It does not pair a device, call a
light, deploy, merge, or replace the live panel.

The reviewed mapping is `desk-light` to `light.desk_light` in
`core/exo_desk_alarm.py`. The alarm switch is independent of ordinary light
control: it appears only as an automation condition and never gates manual
service calls.

## Private runtime preflight (stop on any failure)

Perform this on the private operator host, outside the public checkout.

1. Export/download the exact currently served panel document to a private
   staging directory. Record its path and `sha256sum`; do not paste or commit
   its contents. Confirm the served file and staged file hashes match.
2. Record the current HA config backup/snapshot identifier, panel file owner,
   group, mode, served path, health, pairing/session flow result, three desk
   preset results, and protected-route status. Do not exercise the physical
   light while validating this source packet.
3. In HA, confirm the configured timezone is exactly `Europe/Berlin`; confirm
   `light.desk_light` is the registry-reviewed desk target. Stop if either is
   false or ambiguous.
4. Search the complete HA config and automation registry for the stable IDs
   `exo_desk_weekday_alarm_on_0730_v1` and
   `exo_desk_weekday_alarm_off_0800_v1`, and for an equivalent 07:30/08:00
   desk automation. If either an ID or equivalent behavior exists, do not add
   a duplicate: reconcile the existing item manually and retain its backup.
5. Confirm packages are enabled and identify the existing dashboard/view to
   merge into. Confirm the protected Skeleton route registers exactly
   `exo_desk_alarm_read_v1` and `exo_desk_alarm_set_v1` from
   `config/exo_desk_alarm/operations.json`, requires the existing authenticated
   session and CSRF validation, accepts only boolean `desired`, and delegates to the functions in
   `core/exo_desk_alarm.py`. There must be no unauthenticated or arbitrary HA
   service-call route.
6. Create a private JSON anchor file with exactly `after_third_preset`,
   `options_button`, `head_close`, and `body_close`. Each value must be an exact,
   unique substring of the approved source. The preset anchor must identify the
   third existing desk preset; the options anchor must identify only the
   relevant `Опції` button. Verify each occurs once. Do not publish this file.

## Validate and stage

Copy `home_assistant_package.yaml` under a new HA package filename and merge the
single dashboard card rather than replacing a view. Before installation run the
HA version's supported configuration check (for HA OS, `ha core check`) against
the staged configuration. It must report valid configuration.

Create the transformed panel as a different private staging file:

```bash
python3 scripts/transform_exo_panel_alarm.py \
  --source PRIVATE_CURRENT_PANEL \
  --output PRIVATE_STAGED_PANEL \
  --expected-sha256 APPROVED_64_HEX_SHA256 \
  --anchors PRIVATE_ANCHORS_JSON
```

The transform refuses a hash mismatch, missing/duplicate anchor, in-place
write, or malformed anchor set. Inspect a private diff: only the relevant
`Опції` label becomes `Режими`; one fourth preset-width control, one style
block, and one script block are added. The original three presets, pairing and
session code, and protected routes must otherwise be byte-for-byte present.
Run the staged file through the panel's existing offline syntax/build check.

## Atomic backup and installation

1. Make timestamped, owner-only backups of the HA package/dashboard files and
   current panel file on the same private host/filesystem. Record hashes for
   originals and staged replacements. Never store those files in this repo.
2. Install each staged file to a new sibling temporary path, preserve the
   original owner/group/mode, `fsync` it, and rename it over the destination on
   the same filesystem. Do not truncate or edit the served panel in place.
3. Run the HA configuration check again against installed files. On failure,
   restore backups immediately and stop.
4. Reload input booleans, automations, and the affected Lovelace resource/view
   using the supported HA UI/services. If that HA release cannot safely reload
   a domain, perform one controlled HA restart. Reload/restart the panel service
   only after its syntax check passes.
5. Initial default: from the preflight record, only when
   `input_boolean.desk_weekday_alarm` did not exist before this installation,
   call `input_boolean.turn_on` once. Never repeat this initialization on an
   upgrade/restart. The YAML deliberately has no `initial` key so HA restores
   every later operator choice.

## Independent readback (no physical-light test)

After reload, independently verify all of the following without triggering an
automation or calling a light service:

- HA entity state is `on` on first install, or equals the pre-install operator
  state on update; restart HA once in a maintenance window and verify the same
  state is restored.
- HA's automation trace/config view shows local 07:30 and 08:00 triggers,
  Monday-Friday conditions, the same enable condition on both actions, exact
  target `light.desk_light`, and brightness 100 only on the on action.
- Dashboard shows the named `Будильник` toggle. The panel still has the three
  presets plus a stable equal-width fourth `Будильник` control under `Режими`.
- With the dashboard, change the boolean and independently observe the panel's
  authenticated GET readback; then change it with the panel and independently
  observe HA. A failed PUT/GET must retain last observed display, show the
  error state, and never optimistically claim success. Wait through at least
  two 30-second reads and confirm no layout movement.
- Pairing/session renewal and every existing protected route still pass. The
  operation endpoint rejects an unauthenticated request and non-boolean input.
- A second installation attempt detects the HA stable IDs/equivalent behavior
  and the panel marker and produces no duplicate controls or automations.

## Rollback

Disable both new automations first (without operating the light). Restore the
panel, dashboard, and HA package backups by same-filesystem atomic rename,
preserving ownership/mode. Re-run the panel syntax check and HA configuration
check, reload/restart the affected services, and independently verify the old
panel hash, three presets, original labels, pairing/session and protected
routes. Verify the two stable automation IDs and operation routes are absent.
Leave `input_boolean.desk_weekday_alarm` in place if its state is needed for a
retry; otherwise remove it only after recording the operator choice. Backup
retention/removal is an explicit operator decision.

## Draft PR summary

Proposed title: `Add guarded EXO desk weekday alarm and Modes integration`.
The review should call out the public/private boundary, exact registry mapping,
non-optimistic authenticated operation, persistent first-install behavior,
legacy Safari constraints, fixed four-control layout, synthetic-only tests,
and the separately approved private deployment gate.
