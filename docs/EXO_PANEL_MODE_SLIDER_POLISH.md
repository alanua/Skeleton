# EXO panel mode and slider polish

This public-safe patch extends the exact validated PR #5193 head
`fdc9289433003bb0c6846452a77c4a68e6b59b43`. The guarded v0.6.0 composer
injects checksum-pinned CSS and classic ES5 JavaScript into a separate staging
output. It never edits the private panel or deploys the result.

## Runtime contract

- Disabled opacity is owned by `.exo-slider-group`; the native range and its
  track, fill, and thumb pseudo-elements remain internally opaque. Video seek
  controls use the same path. A white vertical thumb may opt into
  `.exo-white-vertical-thumb`.
- Labels change only from an `exo:authoritative-light-state` event whose detail
  explicitly has `fresh: true` and `available: true`. Desk brightness is shown
  only for the configured presets 20, 60, and 100. WLED shows a non-empty
  authoritative effect name. Every offline, unknown, stale, or non-preset case
  renders `Режими`.
- Existing `Усі режими` or expanded `Основні режими` nodes are moved to the end
  of their existing equal-width flex list. Moving the original node preserves
  its search and pagination bindings. The planned alarm remains the fourth desk
  control created by the base composer.
- A visible close node is removed, which also discards its node-bound direct
  listener. The patch does not replace or alter the existing mode trigger or
  Escape handlers.

The runtime pass is idempotent, so an original private source and recognized
partial source updates produce the same final structure when their exact source
checksum and unique private anchors pass the existing mapping gate. Rollback
remains deletion of the receipt-bounded stage directory.
