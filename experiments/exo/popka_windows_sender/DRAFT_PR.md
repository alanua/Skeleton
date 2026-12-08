# Draft PR handoff (do not publish yet)

Proposed title: `EXO: add bounded source-only Windows AVC sender experiment`

Base: `main` at `20f83462b4619bbb3e9fe68387ffffc234cad407`

Head: parent Runner must fill in the resulting commit SHA after review. This
task intentionally does not commit, push, or create a PR.

Proposed summary:

- add a portable 1280x800/30 synthetic source, BGRA-to-NV12 conversion, monotonic
  timestamps, and a capacity-three drop-oldest queue;
- add a Windows Media Foundation H.264 Main/4.1 encoder that attempts a hardware
  MFT and explicitly reports a software fallback;
- add a DXGI output adapter requiring exact display selection and explicit
  operator capture approval, with disconnect/access-loss teardown;
- keep transport, protocol v3, pairing, encryption, input, virtual display, and
  driver work gated pending review of the pinned upstream and receiver.

Files:

- `experiments/exo/popka_windows_sender/CMakeLists.txt`
- `experiments/exo/popka_windows_sender/README.md`
- `experiments/exo/popka_windows_sender/PROVENANCE.md`
- `experiments/exo/popka_windows_sender/VALIDATION.md`
- `experiments/exo/popka_windows_sender/DRAFT_PR.md`
- `experiments/exo/popka_windows_sender/include/sender/bounded_queue.h`
- `experiments/exo/popka_windows_sender/include/sender/encoder.h`
- `experiments/exo/popka_windows_sender/include/sender/frame.h`
- `experiments/exo/popka_windows_sender/include/sender/nv12.h`
- `experiments/exo/popka_windows_sender/include/sender/sources.h`
- `experiments/exo/popka_windows_sender/src/dxgi_display_capture.cpp`
- `experiments/exo/popka_windows_sender/src/main.cpp`
- `experiments/exo/popka_windows_sender/src/mf_avc_encoder.cpp`
- `experiments/exo/popka_windows_sender/src/nv12.cpp`
- `experiments/exo/popka_windows_sender/src/synthetic_source.cpp`
- `experiments/exo/popka_windows_sender/tests/synthetic_test.cpp`

Before publication, require a Windows build/test receipt and protocol v3 review.
