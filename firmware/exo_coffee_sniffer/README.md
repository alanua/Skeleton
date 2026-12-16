# EXO coffee passive capture firmware v2

This is source-only firmware for a passive, two-channel byte-stream recorder. It identifies itself as `EXO_COFFEE_SNIFFER_V2` and emits protocol-v2 NDJSON on the ESP32-S3 DevKitC-1 UART0 USB bridge at 115200 baud. It does not use networking, Wi-Fi, relays, actuators, appliance transmit, bridge injection, or GPIO output. It does not write or blink the board RGB LED. No PSRAM is required.

Nothing here claims that a GPIO is physically verified. The default build has capture disabled, installs no capture UART driver, and does not touch an RX pin. Capture is enabled only when a dedicated bench build explicitly supplies both `SNIFFER_RX_GPIO_A` and `SNIFFER_RX_GPIO_B` as distinct integer macros after a separate pinout check. There are deliberately no guessed GPIO defaults or board-alias assumptions.

## Builds

PlatformIO is pinned to `espressif32@6.10.0`, Arduino, and the generic `esp32-s3-devkitc-1` board. The configured flash size is the bench-confirmed 16 MB, while `min_spiffs.csv` keeps the application/partition footprint within an 8 MB-compatible layout. USB CDC is not enabled or overridden; the console remains UART0 at 115200.

- `exo_coffee_sniffer` (default): capture disabled unless both RX macros are supplied externally.
- `synthetic_diagnostic`: deterministic internal fixture data, capture disabled unconditionally. Supplying RX macros makes this build fail at compile time. It never installs a UART driver or touches GPIO.

The capture macro allow-list conservatively excludes UART0 bridge GPIO 43/44, ESP32-S3 strapping GPIO 0/3/45/46, native USB GPIO 19/20, flash/PSRAM GPIO 26 through 37 (including octal configurations), and the DevKitC RGB GPIO 48. Passing one macro, equal pins, or a pin outside the allow-list is a compile-time error. This validation is not a substitute for checking the exact module, board revision, appliance isolation, voltage levels, and bench pinout.

`SNIFFER_CAPTURE_BAUD` defaults illustratively to 115200, 8N1, based only on historical EXO 5400 work. The EXO 5500 rate and protocol are unknown. This recorder makes no protocol interpretation and preserves arbitrary bytes from the two independent directions.

## NDJSON protocol

Every output object occupies one newline-terminated JSON line. `HELLO` is attempted at startup and `HEARTBEAT` every two seconds. Both contain:

- `device`: `EXO_COFFEE_SNIFFER_V2`
- `protocol`: integer `2`
- `capture_enabled`, `synthetic`, `firmware_build`, and configured `baud`
- channel `A` and `B` counters: `next_seq`, cumulative `lost_events`, and cumulative `events`

A captured chunk is 1 through 128 bytes:

```json
{"type":"CAPTURE","channel":"A","seq":0,"t_us":123456,"len":3,"hex":"007FFF","lost_events":0,"synthetic":false}
```

`seq` is a channel-specific monotonic integer shared by that channel's `CAPTURE` and `LOSS` records. `t_us` is the monotonic time at which firmware reads or reports the record; it is not an edge or byte-arrival timestamp. `hex` is exactly two uppercase ASCII hexadecimal digits per byte and decodes to exactly `len` bytes.

UART FIFO overrun, driver-ring overflow, framing error, parity error, and output backpressure are discontinuity events. They increment the channel's cumulative `lost_events` and are reported distinctly when queue space permits:

```json
{"type":"LOSS","channel":"B","seq":4,"t_us":124000,"lost_events":1,"reason":"uart_ring_overflow","synthetic":false}
```

`lost_events` counts detected discontinuity/overflow events, never an invented number of lost bytes. If the bounded output queue is already full, queued records are never overwritten; one pending loss notification is emitted after space becomes available, carrying the then-current cumulative counter.

## Capacity and acceptance

The UART drivers use bounded 2048-byte RX rings and bounded event queues. Application output uses 24 fixed records. The loop alternates channels for fair servicing and performs console writes only when the UART0 transmit buffer reports enough free space, keeping the capture path from waiting on USB output.

The 115200 UART0 bridge carries at most roughly 11.5 kB/s before JSON/hex expansion and host/USB scheduling overhead. Two sustained 115200 inputs can therefore exceed output capacity substantially. Backpressure fills bounded queues and can cause explicit loss events; capture is not lossless under sustained aggregate load. A host should continuously drain complete lines, validate monotonically increasing per-channel sequence numbers, verify `hex` length, and treat any sequence gap or `LOSS` as a discontinuity.

Acceptance for a source build is:

1. The default environment compiles without RX macros and reports `capture_enabled:false` without installing UART1/UART2.
2. A bench build with a separately verified, distinct allowed macro pair compiles and uses ESP-IDF UART1/UART2 RX-only matrix routing, with no TX assignment or write API.
3. Invalid, partial, equal, reserved, console, strapping, flash/PSRAM, USB, and RGB selections fail compilation.
4. The synthetic environment produces deterministic alternating-channel records marked `synthetic:true` and cannot activate capture or GPIO.
5. Every emitted line parses as JSON and satisfies the record fields and counter semantics above.

This document intentionally contains no machine-side wiring, live-read, or flashing procedure. No hardware verification is asserted.
