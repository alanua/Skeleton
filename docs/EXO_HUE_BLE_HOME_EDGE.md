# EXO Philips Hue BLE via Home Edge

Status: **REVIEW**. This change prepares a rollout; it does not deploy, pair,
restart, install packages, change Home Assistant, or contact the lamp.

## Decision and boundary

The prepared proxy is `yuzi-co/btproxy` v0.10.0, using its Linux kernel backend
on `hci0`. It speaks the ESPHome Native API, supports active GATT connections,
and supports ESPHome Noise encryption. The kernel backend needs no BlueZ, which
fits the observed Debian 13 state and avoids adding a second Bluetooth owner.
Pin both the release version and the downloaded amd64 asset SHA-256; `latest` is
never an acceptable input. Disable the upstream update check.

This is provisional, not a declaration of hardware compatibility. The project
is young; its kernel backend normally needs root or `CAP_NET_ADMIN` plus
`CAP_NET_RAW`, and upstream has not verified the CSR `0a12:0001`, this Hue White
800, or Home Assistant 2026.12 combination. `fiam/bleproxy` is the fallback to
reconsider only in a new review: it has encrypted active GATT and strong mock
BlueZ tests, but requires installing and operating BlueZ on this node.

Upstream review references:

- <https://github.com/yuzi-co/btproxy/tree/v0.10.0>
- <https://github.com/yuzi-co/btproxy/blob/v0.10.0/SECURITY.md>
- <https://github.com/fiam/bleproxy>
- <https://www.home-assistant.io/connectivity/bluetooth>
- <https://www.home-assistant.io/integrations/hue_ble/>

## Reproducible preparation and approval gate

First stage the exact upstream asset outside this repository and independently
record its SHA-256 and version output. Do not put the binary, API key, lamp
address, host address, or credentials in the PR. Generate the review artifact:

```bash
python3 scripts/prepare_exo_hue_ble.py \
  --request-id issue-5061-rollout-01 \
  --approval-reference Skeleton_Home_Edge.root:issue-5061-rollout-01 \
  --artifact-sha256 <64-lowercase-hex-digest>
```

This command only prints JSON. It rejects a digest placeholder and approval not
bound to the same request. Printing a plan is not execution approval. Every
privileged phase must later be submitted through the signed one-shot
`/usr/local/bin/home_edge_exec --server` path in `privileged_mutation`, with a
fresh per-request `Skeleton_Home_Edge.root:<request-id>` approval. Never bypass
that route with SSH, sudo, apt, a local shell, or an ad-hoc systemd change.

The approved installer request must verify pre-state and the staged hash before
writing, install the binary and a reviewed unit while **disabled and stopped**,
create the 32-byte Noise key directly in a root-readable `0600` file without
printing it or placing it in argv, and force these settings:

```text
-backend kernel -adapter hci0 -connections 1 -scan-mode active
-listen :6053 -update-check=false -encryption-key-file <root-private-path>
```

No UI, metrics listener, USB reset, automatic encryption provisioning, or
automatic update is allowed. A network control must limit TCP 6053 to the HAOS
VM without changing router/firewall state in this PR. Installation and service
start are separate approvals so an unencrypted or unreviewed service can never
appear as an intermediate state.

## Non-live reachability and compatibility tests

Local CI tests only the plan generator. Before the live lamp is touched, use a
mock HCI/ESPHome test or a disposable BLE peripheral whose owner approves it.
Under a separately approved, time-bounded service start, record:

1. `hci0` alone owns USB ID `0a12:0001`; `bluetoothd` and other controller
   owners remain absent. Confirm LE central support, rfkill state, kernel driver,
   and that the proxy reports exactly one active connection slot.
2. A client with no key and one with the wrong key are rejected. The correct
   key connects through the ESPHome API; logs and receipts contain no key.
3. Advertisements traverse the proxy and a disposable peripheral completes
   connect, service enumeration, characteristic read, permitted write,
   notification, disconnect, and reconnect. Record latency and failures.
4. Stop the proxy and prove `hci0` is released. Compare service, port, package,
   HA config-entry, and USB inventory with the baseline.

Failure of any step stops rollout. Do not substitute laptop pairing as proof:
pairing/bond keys are controller-specific and the Hue integration binds control
to the proxy used during setup.

## Device identity and Home Assistant config flow

Before enabling discovery, review the proxy identity shown by btproxy. Confirm
that its unique ID derives from a stable, real Home Edge interface rather than
a VM/container/VPN or locally administered address; record only a redacted ID
in the public receipt. Changing it later creates a second ESPHome entry.

The lamp's marketing name is insufficient. During the physical window, the
operator records the exact Hue model ID shown by Home Assistant and checks it
against the current `hue_ble` supported-model list. An unlisted model remains a
compatibility trial because Hue BLE is designed for more models but does not
claim each is tested. Never commit its Bluetooth address; a factory reset can
change the randomly generated address.

With the encrypted proxy healthy, the operator adds **ESPHome** using discovery
or the Home Edge host and port 6053, supplies the Noise key through Home
Assistant's secret-bearing config flow, and verifies Connectivity > Bluetooth
shows an active-capable proxy. Only then may the operator intentionally put the
lamp in Alexa/Google pairing mode in the Hue app and add **Philips Hue BLE** via
Settings > Devices & services. Do not factory-reset the lamp for this rollout.
No YAML, MQTT, ZHA, Hue Bridge, or USB pass-through entry is part of this plan.

## Physical verification and rollback

Keep the rollout status `REVIEW` until a person observes every item:

- lamp identity/model/room matches the intended physical bulb;
- laptop control remains understood and pairing mode was intentional;
- HA on/off and brightness commands each produce the expected physical result;
- wall-power off/on and proxy restart recover without duplicate devices;
- no unintended BLE device was paired, bonded, or controlled;
- proxy RSSI and repeated connection attempts are stable enough for use;
- rollback was rehearsed or its exact approved request is ready.

Rollback is a fresh approved action: delete the rollout-created Hue BLE and
ESPHome config entries, stop and disable the proxy, restore request-scoped file
backups, remove request-created bond/key material after receipt capture, and
verify the port is closed and `hci0` is released. Do not unpair or reset the lamp
unless a separate approval explicitly names that physical consequence.

## Audit receipt

Each executor call retains its normal signed Home Edge receipt. The rollout
summary uses `skeleton.home_edge.exo_hue_ble_receipt.v1` and binds the request,
approval reference, plan hash, artifact hash, executor receipt hash, redacted
pre/post/rollback state, and operator verification. Store the private receipt
through the existing Home Edge audit persistence flow; publish only its hash
and public-safe summary. `final_status` must remain `REVIEW` until physical
verification and rollback checks are complete. A service being active or a HA
entity appearing is not a successful receipt.
