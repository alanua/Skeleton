# EXO Coffee passive capture firmware v2: dual transport

This source-only ESP32-S3 firmware passively records two RX-only UART directions. The default build has capture disabled, installs no capture UARTs, and touches no machine GPIO. Enabling capture requires two explicit, distinct, separately verified RX GPIO build macros from the conservative allow-list. UART TX is always `UART_PIN_NO_CHANGE`; there is no actuator, arbitrary-GPIO, machine transmit, or command path.

## Transport selection and safety

`SNIFFER_TRANSPORT_MODE` is an explicit build choice: `0` USB (default), `1` WiFi, or `2` AUTO. USB uses the confirmed external UART0 USB bridge and remains provisioning/recovery transport. An unprovisioned device always selects USB. AUTO has exactly one primary transport: it starts/falls back on USB and switches to WiFi only after the outbound connection is authenticated. Every selection change emits a `TRANSPORT` record with a monotonic `transport_generation`, reason, and boot-session identity. Records are dequeued only after one primary transport accepts a complete line, so failover never intentionally fans out or silently duplicates a record. Queue pressure and sequence gaps remain explicit; this is not a lossless claim.

WiFi is station-only and remains off until valid local provisioning exists. Firmware creates no AP, discovery service, network listener, cloud/WAN default, or inbound remote-control surface. It initiates TLS only to the explicitly stored Home Edge host/port, pins the provisioned CA trust anchor, and uses the paired credential inside TLS. Client verification fails closed; `setInsecure` is never used. Reconnect uses non-blocking checks and bounded 1–30 second backoff so UART servicing continues.

Provisioning is an operator-authorized, physical USB-local operation. The persisted NVS namespace contains bounded SSID (32 bytes), password (64), endpoint host (253), port, paired credential (128), and trust anchor (2048). No defaults exist and existing values must not be reset or overwritten without an explicit provision operation. The firmware transport consumes NVS but deliberately does not accept provisioning or commands over WiFi. ESP32 NVS/flash encryption is **not enabled by this project configuration**; the stored configuration must not be described as encrypted. Production deployment therefore requires an independently enabled and verified platform encryption policy.

The host helper `integrations/exo_coffee_transport.py` provides no-echo interactive secret collection (`getpass`) suitable for an explicit USB-local provisioning adapter or an in-process approved secret-manager consumer. It does not read secrets from command-line arguments, dump the environment, log values, or include them in acknowledgments. The acknowledgment contains only field count, validity, and `secrets_redacted:true`. This source draft performs no physical provisioning action.

## Console rate and stream

The known diagnostic console default is 115200 baud. `SNIFFER_CONSOLE_BAUD` may change it only when the build also explicitly defines `SNIFFER_CONSOLE_BAUD_VERIFIED=1`; that flag records operator intent, not test evidence. At 115200 8N1 the aggregate UART0 ceiling is about 11.5 kB/s before USB scheduling and NDJSON/hex expansion. Two sustained capture inputs can exceed it. Higher console rates require a separate sustained-rate stress run that observes sequence, `LOSS`, queue pressure, host parsing, and failover. No higher-rate or lossless performance has been observed or claimed here.

Output is protocol-v2 newline-delimited JSON compatible with the receiver contract: `HELLO`/`HEARTBEAT`, `CAPTURE`, `LOSS`, and `TRANSPORT`. Capture records carry RX direction, per-channel monotonic `seq`, timestamp, 1–128 byte hex `data`, cumulative detected loss, session, primary transport, and generation. Session changes, generation changes, gaps, resets, and `LOSS` are discontinuities a receiver must retain.

## Host WiFi receiver

`LocalTLSReceiver` has no import-time or construction-time socket effects. Starting it is an explicit action and requires a literal private/loopback bind address, nonzero port, server certificate/key file references, client-CA file reference, and paired credential. It rejects `0.0.0.0`, public addresses, missing files, unauthenticated clients, oversized packets/lines, non-RX captures, wrong session origin, and malformed records. It performs no discovery, router/firewall modification, WAN exposure, executor startup, or device command. Certificate files and credentials are private local inputs and must never be committed.

`synthetic_diagnostic` is the only fixture mode. It cannot be combined with capture GPIO and emits marked synthetic data. This repository contains no real credentials, machine commands, flashing steps, or hardware-verification claim.
