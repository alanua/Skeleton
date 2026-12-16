# EXO Coffee ESP32-S3 minimal bench firmware

This source-only bench image identifies itself as `EXO_COFFEE_BENCH_V1`. It does not connect to an appliance or provide appliance controls. The default build has capture disabled and initializes no Wi-Fi, Bluetooth, relay, PWM, or machine-facing transmit path.

## Target and console

- Generic `esp32-s3-devkitc-1` using Arduino on pinned PlatformIO platform `espressif32@6.10.0`.
- Confirmed board flash size: 16 MB.
- Conservative built-in `default_8MB.csv` partition layout. It uses no more than 8 MB and therefore remains within the actual 16 MB flash.
- No PSRAM dependency.
- UART0 console at 115200 baud through the host's external USB-to-UART bridge. Native USB CDC console overrides are intentionally absent.

At startup the firmware emits one JSON-line `HELLO`. Every two seconds it emits one JSON-line `HEARTBEAT`. Both identify `EXO_COFFEE_BENCH_V1` and report `"capture_enabled":false`.

## RGB behavior

The default build performs no RGB GPIO writes and has no blink behavior. Only a separate build with a physically verified addressable-RGB GPIO may define `EXO_VERIFIED_RGB_PIN`; that opt-in path makes one black write through the Arduino core `rgbLedWrite` API. Do not define the macro for an ordinary v1 build or for a pin inferred from a board name.

After flashing an approved standalone board, observe it physically and power-cycle it to confirm that its RGB LED remains dark. An LED that stays lit, flashes, or changes across the power cycle must be investigated before proceeding.

## Capture policy

UART1 and UART2 capture are inactive in v1. The source does not instantiate them, assign RX pins, or allow Arduino to select default TX routing. A future, separate bench build may add RX-only channels only after distinct GPIOs have been validated and supplied explicitly as build macros, with TX disabled explicitly. Until that implementation is reviewed and verified, do not claim capture support.

Do not connect this firmware or board to an appliance. Home Edge will build this exact source independently, then verify boot output and LED behavior on an approved standalone board.

## Build

From this directory, with PlatformIO installed:

```sh
pio run
```
