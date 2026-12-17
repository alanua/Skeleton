# EXO Coffee passive capture firmware v3: local setup and monitor

This source-only draft extends the exact completed issue #5139 candidate at source commit `92ece5fc`. It remains a passive ESP32-S3 dual-UART RX observer: there is no machine TX, command, actuator, RGB blink, guessed BOOT pin, or capture GPIO by default. Both distinct RX pins must be explicitly supplied from the conservative allow-list. USB is the default Home Edge/recovery transport; provisioned WiFi and AUTO retain the v2 behavior.

## Secure setup contract

The temporary hidden SSID is `EXO-Coffee-Setup`. It starts only after a trusted USB-local provisioner writes a fresh per-device WPA2 password (`setup_pass`, at least 16 characters), a separate one-time browser token (`setup_token`, at least 16 characters), and `setup_request=true` in the `exo-portal` NVS namespace. The request flag is consumed at boot. Firmware contains no shared password and never prints or returns either secret. A setup session lasts at most five minutes, permits one station, uses an authenticated HttpOnly/SameSite session plus CSRF header for writes, rate-limits scans, caps inputs, and disables the AP and credential-write routes after success or timeout.

The AP is not a router: this firmware enables no NAT, bridge, captive DNS, interception, port-forward, firewall change, or Internet service. The browser cannot retrieve a phone's saved WiFi password; the operator enters it or uses approved local password-manager autofill. A submitted SSID/password is kept only in bounded RAM while association is verified. It is written to the device-local `exo-transport` NVS namespace only after success, so failed verification leaves the previous configuration untouched. Passwords and tokens are absent from page responses, snapshots, logs, and source. Flash/NVS encryption is **not enabled or verified by this project**, so encryption at rest is not claimed.

The setup page uses HTTP inside the isolated WPA2 AP because this Arduino target has no provisioned device certificate. It must not be exposed on household LAN. After home association, the authenticated outbound TLS Home Edge transport remains the supported local read-only access path; no unauthenticated LAN listener, cloud service, arbitrary endpoint, or public dashboard is enabled. Adding a LAN web listener requires a separately reviewed certificate/authentication design. USB recovery remains available regardless of setup outcome.

## Read-only monitor

The self-contained responsive Ukrainian page has no CDN or external dependency. During the explicitly authorized setup session it shows honest AP/STA and capture status, reconnect/discontinuity generation, cumulative packet/byte/loss counters, and the most recent 12 bounded records separately for A and B. Each record contains device read time, sequence, at most 128 raw bytes as hex, and an explicit synthetic marker. DOM content is assigned with `textContent`; captured bytes are never interpreted as HTML or as Philips recipes/state. Empty or disabled capture is shown as such. Polling is bounded to 1.5 seconds, WiFi scans run asynchronously, and snapshot construction reads only fixed-size copies, so capture servicing never waits on a browser.

## Builds and validation

`exo_coffee_sniffer` is the cable-only, capture-disabled default. `synthetic_diagnostic` emits only clearly marked fixture data and cannot be combined with capture GPIO. A compile-only RX branch may define two verified pins; it must never be flashed or connected to an appliance as part of source validation.

Review tests should cover: setup authorization consumption; AP timeout and one-client limit; login/CSRF failures; scan rate limiting; oversized input rejection; absence of credential echo; successful persistence and failed rollback; fixed snapshot/history/byte limits; synthetic labeling; and continued capture servicing during polling. No hardware flash, AP start, real WiFi association, private credential, or appliance connection is required or authorized by this draft.
