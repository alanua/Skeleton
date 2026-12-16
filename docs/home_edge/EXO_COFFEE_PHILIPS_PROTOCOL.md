# EXO Philips coffee protocol: offline research boundary

## Scope and verdict

This note records public reverse-engineering evidence for a UART exchange between the display and mainboard of some Philips EP 2200/3200-series automatic coffee machines. The companion Python module decodes an already captured, single 12-byte or 19-byte frame. It is source-only and offline: it opens no serial port, discovers no device, generates no command, and transmits nothing.

The protocol is **not established as a Philips-wide protocol**. Model, production-site, board, UI, and firmware revisions may differ. In particular, public work on the 5400 series reports incompatible revisions, longer diagnostic frames, timing constraints, and counters. Those are not accepted by this decoder.

## Evidence ledger

The primary technical evidence used here is the community-maintained [EP2231 protocol capture analysis](https://github.com/thiesgerken/esphome-philips-ep2231/blob/main/protocol.md), including its linked raw captures. It reports:

- display-to-mainboard frames of exactly 12 bytes beginning `D5 55`;
- mainboard-to-display frames of exactly 19 bytes beginning `D5 55`;
- bytes 3–6 of the 12-byte form as one opaque machine identifier;
- a checksum matching non-reflected CRC-16/CCITT, polynomial `0x1021`, nominal initial value `0xAAAA`, projected to two six-bit symbols; and
- display-response byte meanings inferred from observed LEDs and button interaction.

The checksum analysis reportedly reproduces 145 accepted captures across eight identifiers. It also explains an important uncertainty: four CRC result bits are discarded, so 16 initialization/xor-out pairs fit the available 12- and 19-byte captures. `0xAAAA`/`0x0000` is a useful representative, not proof of unique internal parameters.

Corroborating projects demonstrate why revision claims must remain narrow:

- [TillFleisch/ESPHome-Philips-Smart-Coffee](https://github.com/TillFleisch/ESPHome-Philips-Smart-Coffee) documents the display/mainboard man-in-the-middle approach for 2200/3200 machines.
- [markobel/Philips-EP5400-ESPHome](https://github.com/markobel/Philips-EP5400-ESPHome) reports that another 5400 revision required different packet values, strict timing, dual counters, and 125-byte diagnostic packets.
- Philips service documentation distinguishes standard and extended protocols and production variants; it does not publicly establish that this community frame layout applies to all EP machines.

These are hobbyist reverse-engineering sources, not a Philips specification. Their command examples are evidence about captured traffic only and do not authorize replay.

## Implemented offline interpretation

For a 12-byte frame, the decoder exposes the instruction byte, preserves bytes 3–6 exactly, reports only evidence-backed candidate model labels, and exposes button fields as raw bit values. An unknown identifier remains unknown.

For a 19-byte frame, it labels observed display codes for beverage, bean, volume, water, waste/warning, and play/pause indications. These are **panel indications**, not verified physical sensor readings. Offsets 7, 12, and 13 remain explicitly unknown. Values outside specifically observed codes are preserved as raw integers rather than invented states.

By default a checksum mismatch fails closed. Audit callers may set `require_checksum=False` to inspect a damaged capture, but the result retains `checksum_valid=False`. Inputs must use the exact supported length, the `D5 55` header, and six-bit symbols after that header. Text parsing accepts complete byte tokens only and is capped at 4096 bytes.

Example, entirely offline:

```python
from integrations.philips_coffee_protocol import decode_frame

frame = decode_frame("D5 55 00 01 02 00 03 00 00 00 3C 2B")
assert frame.checksum_valid
assert frame.machine_candidates == ("EP2231",)
```

## Known gaps and prohibited extrapolations

- No EXO-owned physical capture, exact target model, serial/production site, board part number, firmware version, electrical levels, pinout, or baud-rate evidence was supplied for this task.
- The mapping is not validated for 4300, 4400, 5400, 5500, Baristina, Café Aromis, Saeco vending, or any other family.
- A machine identifier is an observed four-byte selector, not a cryptographic identity and not proof of the attached appliance model.
- LED indications do not prove water level, waste-bin state, temperature, readiness, or mechanical safety.
- The decoder does not infer brewing state, counters, recipes, temperature, maintenance safety, or availability from unknown bytes.
- It does not split a live byte stream, recover synchronization, tolerate arbitrary framing, or decide which endpoint emitted a capture except by the two evidenced lengths.

## Safety and future verification gate

No hardware command is allowed by this deliverable. Do not connect this module to a UART writer, replay published button frames, bypass the original display, or use decoded indications to start brewing. Appliance mains voltage, hot water/steam, heaters, grinders, pumps, moving mechanisms, and protocol collisions create hazards outside this source-only audit.

Any later hardware phase requires separate authorization and, before mutation, exact appliance identity, non-invasive electrical-level and pinout verification, passive captures from both directions, revision-specific framing/checksum confirmation, collision and fail-safe analysis, and an operator-reviewed safety plan. Until then, revision status remains `unknown`, and passive/offline analysis is the only supported use.
