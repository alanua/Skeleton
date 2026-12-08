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
