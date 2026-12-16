# Philips 5400 historical capture decoder

## Scope and safety boundary

`integrations/philips_5400_protocol.py` is a pure Python, offline-only decoder
for previously recorded bytes. It has no encoder, command builder, transport,
serial, network, electrical, flashing, or live-device functions. It does not
claim hardware compatibility or availability. Philips 2200/3200 and the exact
5500 protocol are outside scope.

The two semantic reference configurations are `OLD_5400_0A` and
`MARKOBEL_5400_0C`. `EP5547_90_UNKNOWN` is deliberately structural-only and
returns no verified semantic capability claims. The implementation was
independently authored from the facts identified in the task: the historical
5400 source blobs `0a44b07aad73d81e68a37890240e8a5ed2718d31` and
`aa92de7408429ce0675ee5628759c429bac0c1d5`. Those hashes identify blobs, not
commits. No upstream tests or pinned commits are claimed.

## Framing and API

A supported frame is exactly:

`AA AA AA | command | counter | N | N body bytes | CRC32 | 55`

Its total size is `N + 11`. CRC is standard reflected IEEE CRC-32 over
`command`, `counter`, `N`, and the body. CRC bytes default strictly to little
endian. Big endian can be selected explicitly for capture analysis; the decoder
never silently accepts both. `D5 ... 55` CRC16 framing is rejected.

Instantiate `Philips5400Decoder` with an explicit reference variant, then call
`feed(data, direction=..., timestamp=..., now=...)`. Directions have independent
buffers. `finalize()` emits a diagnostic for any incomplete capture suffix.
Caller timestamps and `now` are optional; the module never reads wall-clock
time. Parsed frames retain variant, declared revision, direction, timestamp,
raw bytes, unknown command/body, counter, length, and configured CRC order.

Storage is bounded by `max_buffer` (at least 266 bytes, enough for the largest
one-byte-length frame). Parsing work is linear resynchronization over that
bounded buffer. Noise, buffer eviction, bad CRC, bad trailer, unsupported
framing, incomplete-candidate resync, and truncated final data produce explicit
diagnostics.

An incomplete candidate is normally retained because an embedded
`AA AA AA` or `55` may be ordinary body data. If a later header already forms a
complete frame with a valid trailer and configured-order CRC, the incomplete
prefix is diagnosed and skipped. A CRC/trailer failure advances one byte and
rescans, so a valid subsequent frame is not silently discarded.

## Conservative semantics

Opcode `90` requires exactly 10 body bytes for `OLD_5400_0A` and exactly 12 for
`MARKOBEL_5400_0C`; the opposite width is reported as a mismatch. Fields are
preserved as raw values. The old three-byte type tuple remains ambiguous, and
no duplicate drink ID is selected. Its second nominal volume is described only
as extra water for an Americano and otherwise ambiguous. The newer foam byte is
not treated as the older milk-mode meaning. Unknown flags, constants, types,
and firmware remain raw.

For `MARKOBEL_5400_0C`, `B0` exposes only candidate state `body[0]` and warning
flags `body[3]`; bits `0x40` and `0x80` are candidate water and tray/bin-open
observations, with all other bits retained. `BB body[29]` maps candidate codes
`03`, `05`, and `14` only, and preserves unknown codes. `B5` remains unknown.
Minimum lengths are guarded.

Command counters, and the `FF` and `FE` observation channels, remain separate.
Counter wrap from 255 to 0 is not an error. Optional duplicate annotation uses
the complete frame plus direction within a caller-configured timestamp window.
Optional freshness uses caller-provided `now` and TTL. Neither an ACK nor any
other decoded byte proves brewing, ready-to-brew, or physical state. The data
does not verify physical temperature, dose, measured flow/volume, or an
individual-family profile.

## Behavioral test matrix

| Behavior | Test coverage |
| --- | --- |
| IEEE CRC reference and fixed independently derived fixture | `test_standard_crc_and_fixed_independent_fixture` |
| Both recipe widths, cross-variant rejection, ambiguity, Americano meaning | `test_both_recipe_widths_and_cross_variant_rejection` |
| Unknown flags/types and unverified 5500-like variant | `test_unknown_recipe_flag_and_unverified_variant_have_no_claims` |
| Strict little/big endian CRC modes | `test_crc_byte_order_is_strict_and_explicit` |
| Every chunk split and concatenated packets | `test_every_split_of_a_frame`, `test_multiple_frames_embedded_markers_long_bb_and_directions` |
| Long `BB`, embedded header/trailer bytes, independent directions | `test_multiple_frames_embedded_markers_long_bb_and_directions` |
| Bounded noise and recovery after CRC, trailer, and false-length corruption | `test_noise_bounds_and_recovery_from_crc_trailer_and_incomplete_length` |
| Partial header, missing tail, and explicit D5 rejection | `test_missing_tail_partial_header_and_d5_crc16_are_explicit` |
| Mainboard/warning minimum lengths, known bits/codes, unknown preservation | `test_mainboard_warning_unknowns_and_minimum_lengths` |
| Counter wrap, FF/FE separation, caller-time stale/duplicate annotations | `test_counter_wrap_keepalive_separation_stale_and_duplicate_annotations` |
| Revision, direction, time, raw bytes, unknown command/body | `test_declared_metadata_and_unknown_command_preserved` |

## Validation

Run from the repository root:

```text
python3 -m pytest -q tests/test_philips_5400_protocol.py
................................                                         [100%]
32 passed in 0.25s

git diff --check
(no output; exit 0)
```

These are local offline behavioral tests only; they are not upstream or
hardware tests.
