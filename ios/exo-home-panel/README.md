# EXO Home Panel — iOS 9 shell (stage 1)

This directory is a source-only feasibility package for an original iPad mini
(armv7, iOS 9.3.5). It is not signed, installed, paired with a device, or
connected to Home Assistant. The baseline uses only public UIKit, WebKit and
Security APIs and loads a neutral fixture from the application bundle.

## Runtime boundary

`EXOPanelViewController` creates an ephemeral `WKWebView`, permits only bundled
`file:` and `about:` navigation, and exposes the allowlisted
`exo.panel.state.v1` bridge. A random per-process token is injected into the
main local frame. Every request also needs a bounded request ID and action. The
bridge accepts only:

- `read_state`
- `set_brightness` with `value` in `0.02...1.0`
- `set_awake` with a Boolean `value`
- `display_off` / `display_on`
- `reload_assets`

Responses are emitted as `exo-native-state` DOM events. The checked-in schema
at `Contracts/panel-policy-v1.json` is the proposed future HA adapter boundary;
it is not a network endpoint. An eventual adapter must authenticate outside
this app, translate only this allowlist, reject replayed request IDs, and remain
subject to Skeleton approval/audit policy. Do not expose the WebKit bridge or
an HTTP listener to the LAN or internet.

`display_off` is deliberately a **local fallback**: it covers the web view with
black and sets the public brightness control to 0.02. It does not turn off the
backlight, lock the device, or prove physical sleep. iOS may still sleep under
its own policy when `set_awake` is false. Conversely, `idleTimerDisabled=YES`
only asks iOS to prevent automatic idle sleep while this foreground app is
active; it cannot wake a sleeping device.

The original brightness and idle-timer setting are captured when foreground
policy is first applied and restored on resign-active, termination, and
controller teardown. They are captured again after the next activation so a
setting changed outside the app is not overwritten with a stale value.

## EXO web asset handoff

There is no EXO frontend bundle in this repository. Until one is supplied,
`Resources/Panel/index.html` is the offline fixture and contains no user data,
credentials, telemetry, or remote URLs. Asset handoff is an explicit build
input:

1. Produce the existing EXO frontend as static, iOS-9-compatible files. Avoid
   ES modules and syntax unsupported by the iOS 9 JavaScriptCore runtime, or
   transpile/polyfill them.
2. Review the output for credentials, personal data, remote origins, service
   workers and dynamic ingress. None belong in this bundle.
3. Replace the contents of `Resources/Panel/`, retaining `index.html`. Add the
   entire directory to the app target as a folder reference named `Panel`.
4. Run `python3 -m pytest tests/test_exo_home_panel_ios9.py` and perform the
   offline/reload tests below. `reload_assets` reloads the immutable signed app
   bundle; it does not download or update files.

## Toolchain and build feasibility

The lowest-risk historical build host is macOS High Sierra with Xcode 9.4.1:
that Xcode generation can target iOS 9 and emit 32-bit armv7 code. Create an
Objective-C iOS Application target and add `Source/*`, `Resources/Info.plist`,
`Resources/LaunchScreen.storyboard`, and the `Panel` folder reference. Set:

```text
IPHONEOS_DEPLOYMENT_TARGET = 9.0
ARCHS = armv7
VALID_ARCHS = armv7              # Xcode 9 only
TARGETED_DEVICE_FAMILY = 2
CLANG_ENABLE_OBJC_ARC = YES
```

Link UIKit, Foundation, WebKit and Security. Build first without signing:

```sh
xcodebuild -target EXOHomePanel -sdk iphoneos -configuration Debug \
  CODE_SIGNING_ALLOWED=NO build
```

New Xcode releases and current macOS hosts may no longer emit armv7 or run this
legacy Xcode. Xcode 9.4.1 also predates current signing services, so possessing
a modern developer identity does not by itself prove install feasibility.
Actual installation needs a compatible trusted Mac, a valid Apple provisioning
profile that includes the device, and a still-supported signing path. This
repository contains no signing identity, team ID, UDID, or profile.

**Installation approval gate:** stop after an unsigned build. Signing, device
pairing, profile changes, installation, Guided Access/Single App Mode changes,
or any physical action require explicit owner approval in a separate task.

## Real-device acceptance (after approval only)

1. Cold-launch offline and confirm the bundled fixture appears with no network.
2. Background/foreground twice; verify pre-launch brightness and Auto-Lock
   behavior are restored while backgrounded and on exit.
3. Exercise boundary values 0.02 and 1.0; reject values outside that range,
   missing/wrong tokens, unknown actions, oversized IDs, and non-file links.
4. Trigger local blank/on and confirm the state readback distinguishes
   `locally_blanked` from `physical_display_power: unknown`.
5. Trigger local asset reload while offline and verify the same signed bundle
   returns without state corruption or a crash.
6. Leave `set_awake=false` long enough for configured Auto-Lock; verify iOS can
   sleep. Manually wake it and confirm the app never claims it caused the wake.
7. Force-quit and relaunch; verify no stale brightness or idle setting remains.

No Apple toolchain or iPad is available in repository CI, so these steps cannot
be claimed by the source tests.

## Managed and modified-device alternatives (assessment only)

- Supervised-device MDM Single App Mode can provide a stronger kiosk posture,
  but enrollment/supervision normally erases or reprovisions the device and
  requires an MDM control plane. Compatibility of the chosen MDM with iOS 9
  must be verified. It does not make this app able to power on after a flat
  battery, bypass boot passcodes, or guarantee recovery after an app/OS fault.
- Guided Access is a local, manually enabled user feature, not unattended
  fleet management. After reboot, passcode prompts and manual recovery may be
  required.
- Jailbreaking could expose private power/launch controls, but adds exploit,
  persistence, supply-chain and recovery risk. A reboot may disable a
  semi-tethered jailbreak or require a computer; a boot loop or failed tweak
  can require restore, potentially losing the ability to remain on iOS 9.

Those alternatives are documentation only. This stage executes no exploit,
MDM action, firmware change, privileged API, reboot, wake, or recovery action.
