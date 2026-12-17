# EXO Coffee passive capture firmware: local Wi‑Fi setup

This source-only firmware remains a passive ESP32-S3 dual-UART RX observer. It has no machine TX, command, actuator, LED activity, guessed BOOT pin, or capture GPIO by default. Both distinct RX pins must be explicitly supplied from the conservative allow-list (GPIO 38 and 47 are excluded). USB is the default Home Edge and recovery transport. Wi‑Fi transport is optional and still requires its separately provisioned TLS host, credential, trust anchor, and port.

## Local entry and Wi‑Fi joining

Setup starts only after a trusted USB-local provisioner writes a fresh per-device WPA2 password (`setup_pass`, at least 16 characters), a separate one-time browser token (`setup_token`, at least 16 characters), and `setup_request=true` into the `exo-portal` NVS namespace. The request and both stored setup secrets are consumed at boot. Firmware contains no shared secret and never prints or returns one. No AP starts unless this protected request is present.

On the phone, manually join the hidden `EXO-Coffee-Setup` network using that WPA2 password, then open exactly:

~~~text
http://192.168.4.1/#<one-time-browser-token>
~~~

The token stays in the URL fragment, which is not sent in the HTTP request. The self-contained page immediately removes the fragment with `history.replaceState`, exchanges the token once by POST, and thereafter uses an HttpOnly/SameSite session cookie plus an exact CSRF header. The submit button remains disabled until that exchange succeeds, so a failed script cannot submit the password with a default GET. There is no visible login panel. HTTP is used only inside this one-client WPA2 setup AP; every handler rejects connections whose local interface is not the AP address. There is no captive DNS, NAT, bridge, public/LAN listener, external asset, dashboard, monitor, or capture/diagnostic data route.

The single Ukrainian phone screen scans automatically with a bounded wait, while always allowing manual SSID entry. It accepts a masked Wi‑Fi password and starts association with one **Підключити** action. The submitted network must become the actually connected SSID before it is saved. The phone polls a short progress/result endpoint; on success the AP remains briefly so the result can arrive, then its HTTP server and AP stop. On failure the previous working Wi‑Fi configuration is restored and the same form can retry. Setup also stops after five minutes.

Saved association details live independently in the `exo-wifi` NVS namespace. Persistence is read back and checked; a write failure restores the last valid configuration. An open network is supported with an empty password. Flash/NVS encryption is not enabled or verified here, so encryption at rest is not claimed. A verified saved network is joined at boot even in USB mode and without Home Edge transport credentials. That association never emits captured data unless the separate `exo-transport` TLS configuration is valid; USB remains available.

## Capture and builds

Independent dual RX-only capture, bounded queue and NDJSON record format, USB/Home Edge output, transport recovery, conservative pin checks, and synthetic compile diagnostics remain unchanged. The USB TX ring is sized for a complete bounded record, and TLS partial writes resume without duplicating a record prefix. No UART bytes or subsystem diagnostics enter the HTTP portal.

`exo_coffee_sniffer` is the cable-only, capture-disabled default. `synthetic_diagnostic` emits clearly marked fixture data, including loss records, and cannot be combined with capture GPIO. Validation is compile-only: do not flash hardware, start an AP, associate to a real network, use private credentials, or connect an appliance.
