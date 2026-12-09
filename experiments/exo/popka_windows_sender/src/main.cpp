#ifdef _WIN32
#include "sender/bounded_queue.h"
#include "sender/encoder.h"
#include "sender/nv12.h"
#include "sender/sources.h"

#include <Windows.h>
#include <fstream>
#include <iostream>

int main(int argc, char** argv) {
  using namespace exo::sender;
  if (argc != 2) {
    std::cerr << "usage: popka_synthetic_sender OUTPUT.h264\n"
                 "offline synthetic encode only; no network or display capture\n";
    return 2;
  }
  const HRESULT com = CoInitializeEx(nullptr, COINIT_MULTITHREADED);
  if (FAILED(com)) { std::cerr << "CoInitializeEx failed\n"; return 1; }
  try {
    const VideoConfig config{};
    SyntheticSource source(config);
    BoundedQueue<Nv12Frame> queue(3);
    auto encoder = make_media_foundation_avc_encoder(config);
    std::ofstream output(argv[1], std::ios::binary | std::ios::trunc);
    if (!output) throw std::runtime_error("cannot create output file");
    std::cout << "encoder=" << encoder->capability().implementation_name
              << " hardware=" << (encoder->capability().hardware_accelerated ? "yes" : "no") << '\n';
    for (uint64_t sequence = 0; sequence < 90; ++sequence) {
      queue.push(bgra_to_nv12(source.frame(sequence)));
      if (auto frame = queue.try_pop()) {
        if (auto unit = encoder->encode(*frame))
          output.write(reinterpret_cast<const char*>(unit->bytes.data()), unit->bytes.size());
      }
    }
    while (auto unit = encoder->drain())
      output.write(reinterpret_cast<const char*>(unit->bytes.data()), unit->bytes.size());
    std::cout << "frames=90 target_fps=30 queue_drops=" << queue.dropped()
              << " output=" << argv[1] << '\n';
  } catch (const std::exception& e) {
    std::cerr << "encode failed: " << e.what() << '\n';
    CoUninitialize();
    return 1;
  }
  CoUninitialize();
  return 0;
}
#endif
