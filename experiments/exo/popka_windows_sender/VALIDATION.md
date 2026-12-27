# Validation receipt

Validation host: Linux runner, 2026-12-08 UTC. Base/head before edits:
`20f83462b4619bbb3e9fe68387ffffc234cad407` (working-tree changes are intentionally
uncommitted for the parent runner).

## Executed

Direct portable build, with warnings promoted to errors:

```sh
g++ -std=c++20 -Wall -Wextra -Werror -pedantic \
  -I experiments/exo/popka_windows_sender/include \
  experiments/exo/popka_windows_sender/src/synthetic_source.cpp \
  experiments/exo/popka_windows_sender/src/nv12.cpp \
  experiments/exo/popka_windows_sender/tests/synthetic_test.cpp \
  -o /tmp/popka-windows-sender-build/sender_synthetic_test
/tmp/popka-windows-sender-build/sender_synthetic_test
```

Observed result:

```text
PASS synthetic_frames=90 target_fps=30 virtual_duration_ms=3000 processing_elapsed_us=33756 queue_capacity=3 drops_under_overload=2
```

This is 90 generated/converted frames representing exactly 3.000 s at the
30 fps target (virtual cadence: 30.0 fps). The measured 33.756 ms is aggregate
CPU processing time for reduced 128x80 test frames, or 0.375 ms/frame; it is not
an encode, end-to-end, pacing, or network-latency measurement. Queue capacity is
three frames, so the design target is <=100 ms of queued source video at 30 fps.
The overload test measured two intentional oldest-frame drops after five pushes
without reads.

`git diff --check` completed successfully. It produces no output for these new,
untracked files, so the same whitespace check must be repeated after the parent
stages or otherwise includes them in a diff.

Portable source identities at validation time:

```text
f56615e4c1cbdf31594a06ed983c0897e30e152319dc68768c53d5eac747a1dd  src/synthetic_source.cpp
8f166b57937b5e182664584758f114555a7ebe1a03e3ec393bdb5a45d84dbb69  src/nv12.cpp
b019ac4f065b2d7c02bffc75ebfee937938668ae39d539674732bdae1d7425a4  tests/synthetic_test.cpp
```

## Unavailable / unverified

- CMake/CTest recipe: blocked on this runner because `cmake` is not installed
  (`/bin/bash: cmake: command not found`). The equivalent test was compiled and
  executed directly as shown above.
- Windows Media Foundation/D3D11/DXGI compile and runtime: unverified because
  this is a Linux host with no Windows SDK, MSVC, Media Foundation, display
  adapter, or matching cross-compiler.
- Hardware/software MFT selection, raw AVC artifact frame count, actual encode
  fps, encode latency, and capture teardown: not measured here.
- PopkaDisplay revision, protocol v3, matching receiver, and prior REA inventory:
  unavailable in the checkout, so no network compatibility claim or test exists.

## Native Windows follow-up (5060)

Windows 10 x64 build 19045; Visual Studio 2022 Build Tools 17.14.42, MSVC 19.44, SDK 10.0.26100.0. Release build and CTest 1/1 passed with assertions enabled (/UNDEBUG). Added strmif.h for ICodecAPI; reject asynchronous MFT until an event-driven adapter exists, omit unnecessary initial flush on a fresh transform, and report fallback reason. Hardware transform was asynchronous; synchronous software Media Foundation AVC encoder selected (GOP, CBR, low-latency controls configured). Offline 90-frame synthetic encode completed in 2348 ms including initialization, zero queue drops, exit 0. Output 2325710 bytes; SHA256 9f5066b15ee50af0ac3a3f791361dffb780ac6454f2b1d8157478e4295d04182. Independent FFprobe counted 90 frames of H.264 Main at 1280x800; raw-stream r_frame_rate 60/1 is not proof of presentation cadence. FFmpeg full decode exit 0. Target input 30 fps; not a paced live test. EXE SHA256 7e350f828593c69b758b626d5f00722377264654129b4cd97737b2d03a1199e5. No physical capture, hardware encoding, network transport, tablet installation or switch was verified.
