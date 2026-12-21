# EXO Metro registered Home Assistant bridge v2

This is the canonical Metro HA bridge. It exposes authenticated, same-origin,
no-store state and only typed power, brightness, and operator-confirmed mode
mutations. It never accepts HA domains, service names, hosts, entity ids, or
credentials from the browser. Operations run serially and report success only
after an independent HA read verifies the postcondition. Errors stay isolated
to the affected device.

## Required read-only runtime intake

No target runtime data was available while producing this public-safe change,
so no real entity binding is claimed. On home-edge-01, an operator must approve
one read-only Home Assistant entity-registry export containing only id,
entity_id, config_entry_id, disabled_by, and hidden_by. Separately, private
configuration must map each known Skeleton identity (metro-desk,
metro-tv-backlight, metro-lava, metro-television) to one exact exported registry
id. Do not infer this mapping from order, friendly name, WLED node, area,
desk/TV/lava labels, or the number of returned lights. Missing, disabled,
hidden, duplicate, wrong-domain, and unknown bindings stay disabled.

The private operation registry may then attach exact registered operation ids
to each resolved identity. Only set-power and set-brightness should normally be
registered. A mode remains absent unless the operator confirms both its display
label and fixed registered operation value. Generic ha.service_call must not be
exposed through Metro.

## Approved deployment

No deployment or physical action is part of this change. After merge, with a
separate operator approval:

1. Back up the current Metro unit/service files and private binding file.
2. Obtain the bounded read-only intake above and review every proposed mapping.
3. Configure the existing registered HA client, serial registered dispatcher,
   append-only audit sink, device-session verifier, CSRF verifier, and one-shot
   approval verifier. Credentials remain in the existing server-side broker.
4. Call resolve_runtime_registry and inspect disabled/enabled results before
   registering any mutation.
5. Mount MetroHAEndpoint.handle at /api/exo/metro/ha/state and
   /api/exo/metro/ha/operations in the existing authenticated Metro server.
   Serve the original layout over the same origin with the existing
   Secure/HttpOnly/SameSite session cookie, inject CSRF and one-shot approval
   values into meta tags exo-csrf-token and exo-approval-token, retain calendar
   authorization, and retain the original 20px screen insets.
6. Run python3 -m pytest -q tests/test_exo_metro_ha_v2.py on target. First
   deploy with every operation omitted; verify state and separate errors.
7. With explicit per-device approval, enable one operation, issue one canary,
   independently verify HA state, and inspect its sanitized audit event. Repeat
   serially; never bulk-enable or use a parallel executor.

## Rollback

Disable the Metro operation registry first, leaving read-only state available.
Restore the backed-up unit and private binding files, restart only the Metro
service, and verify operation requests fail closed. If state projection is also
suspect, unmount both HA routes and restore the prior states-summary and canary
configuration. Do not delete HA entities, integrations, credentials, or device
configuration; this source change requires no physical rollback.
