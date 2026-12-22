# Exo panel footer v1.5 offline patch

This public-safe transformer changes only the two `Metro` literals guarded by
the unique `exo-footer-signature` element and its single timer script. It uses
no browser APIs or JavaScript syntax beyond the existing source, so the staged
HTML remains compatible with Safari 9. The live/private file is never edited.

## Install and read back

On the private runtime, first capture the exact live HTML to a local working
file and independently record its expected SHA-256. Then run:

```sh
SOURCE=/private/operator/exo-panel.live.html
STAGED=/private/operator/exo-panel.v1.5.staged.html
EXPECTED_SHA256='<64 lowercase hex characters recorded from the exact source>'

python3 scripts/exo_panel_footer_version_v15.py \
  --source "$SOURCE" \
  --output "$STAGED" \
  --expected-sha256 "$EXPECTED_SHA256"
```

The command fails closed on a hash mismatch, missing or duplicate footer, an
ambiguous timer script, an unexpected number of `Metro` literals, or a
different pre-existing output. Repeating the same command reports
`status=unchanged`.

Read back the separate staged artifact before any private activation:

```sh
sha256sum -- "$SOURCE" "$STAGED"
grep -nF 'id="exo-footer-signature"' "$STAGED"
grep -nF 'Metro v1.5' "$STAGED"
test "$(grep -oF 'Metro v1.5' "$STAGED" | wc -l)" -eq 2
cmp --silent "$SOURCE" "$STAGED"; test $? -eq 1
```

The count for `Metro v1.5` must be exactly two occurrences: the initial footer
and timer updater. Review the complete diff using the private runtime's normal
tool, then activate the staged file through its existing deployment procedure.
This repository deliberately supplies no deployment operation.

To roll back before activation, remove only the staged artifact safely:

```sh
STAGED_SHA256="$(sha256sum -- "$STAGED" | awk '{print $1}')"
python3 scripts/exo_panel_footer_version_v15.py \
  --rollback \
  --output "$STAGED" \
  --expected-sha256 "$STAGED_SHA256"
```

After activation, rollback is the private runtime's existing restore procedure
using the unchanged source captured above; this patch does not alter it.
