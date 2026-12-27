# Bounded Windows AVC sender experiment

This directory is a source-only, offline prototype. It is not a remote monitor,
does not create an extended/virtual display, and contains no transport, pairing,
input injection, driver installation, firewall, Android, or production-runtime
changes. The default executable accepts only a synthetic source and writes a
local raw H.264 elementary stream.

## Boundary and capability report

- Target: synthetic BGRA 1280x800 at 30 fps, converted to NV12 and encoded as
  H.264 Main Profile, level 4.1, progressive, 6 Mbit/s, nominal two-second key
  frame interval. Media Foundation receives explicit frame size/rate, aspect,
  bitrate, profile, level, and input pixel format attributes. GOP, CBR, and
  low-latency controls are requested through `ICodecAPI`; support or rejection
  is included in the printed encoder capability string.
- Encoder selection enumerates a Media Foundation hardware MFT first. If none
  activates or configures, it explicitly reports and uses the registered
  synchronous software MFT fallback. Hardware acceleration is never assumed.
- The live-source boundary uses a capacity-three drop-oldest queue. Timestamps
  are monotonic 100 ns units derived from frame sequence for synthetic input and
  `steady_clock` for capture. This bounds queued video to at most 100 ms at the
  30 fps target (plus in-flight conversion/encoding time).
- The DXGI adapter enumerates adapter/output identities and requires both an
  exact identity and `operator_approved_active_capture=true`. It rejects capture
  without that explicit per-process approval, detects identity changes, and
  releases duplication, D3D device, and context on disconnect/access loss.
  The synthetic executable never constructs this adapter.
- Capability failures include the failed MF/DXGI operation and HRESULT. The
  executable prints the selected encoder and whether it is hardware backed.

The queue is intentionally low-latency rather than lossless. A future receiver
must tolerate access-unit loss or request/recover at an IDR boundary. The
`ICodecAPI` controls remain MFT-specific capabilities and are reported rather
than presumed. A rejecting MFT can still encode with its own defaults, which is
why the exact capability string belongs in every physical test receipt.

## Build and offline test

Portable source/queue/conversion test (Linux, macOS, or Windows):

```sh
cmake -S experiments/exo/popka_windows_sender \
  -B build/popka-windows-sender -DBUILD_TESTING=ON
cmake --build build/popka-windows-sender
ctest --test-dir build/popka-windows-sender --output-on-failure
```

Windows encoder build and three-second offline artifact (Visual Studio 2022,
Windows 10/11 SDK, x64 Developer PowerShell):

```powershell
cmake -S experiments/exo/popka_windows_sender `
  -B build/popka-windows-sender -A x64 -DBUILD_TESTING=ON
cmake --build build/popka-windows-sender --config Release
ctest --test-dir build/popka-windows-sender -C Release --output-on-failure
build\popka-windows-sender\Release\popka_synthetic_sender.exe synthetic.h264
Get-FileHash -Algorithm SHA256 synthetic.h264
```

Record the printed encoder identity/hardware flag, artifact SHA-256, byte size,
wall-clock encode time, and decoder-observed frame count before comparing actual
fps/latency with the 30 fps / <=100 ms queued targets. A raw `.h264` artifact is
local test evidence only; it has no Popka wire framing or authentication.

## Protocol and provenance gate

Requested upstream reference: PopkaDisplay, MIT licensed, revision
`dc1fbff77af0657bd57be6c74d4f7ff1d0f69568`. That revision and the prior REA
source inventory are not present in this Skeleton checkout, so their contents
could not be inspected offline. No upstream code was copied. The only reviewed
local EXO boundary available here is the Android release/auth contract history;
this experiment deliberately has no dependency on or modification to it.

Consequently protocol v3 wire integration is blocked. Do not invent packet
layout or downgrade security. Before adding any network code, review the exact
pinned source and matching receiver and document: version/capability handshake,
AVC parameter-set and access-unit framing, authenticated encryption and replay
rules, pairing identity/key lifecycle, input authorization, disconnect/error
semantics, and license notices. Plaintext or unauthenticated transport is never
an acceptable fallback.

All original files in this directory are licensed under the repository's
top-level license. Windows API names and constants are used via the Windows SDK;
there are no vendored binaries or third-party source files here.

## Next bounded physical test

On an isolated Windows development host, first run only the synthetic command,
decode/count the local artifact, and capture the measurements above. If it
passes, enumerate displays for operator review without connecting. A later,
separately approved test may select one exact independent physical output and
set the approval field for a short capture/teardown test. Do not install a
virtual-display driver, capture an active desktop, pair, or open a network path
as part of either test.
