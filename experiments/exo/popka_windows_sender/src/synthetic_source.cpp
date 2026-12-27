#include "sender/sources.h"

#include <stdexcept>

namespace exo::sender {

SyntheticSource::SyntheticSource(VideoConfig config) : config_(config) {
  if (!config.width || !config.height || !config.frames_per_second) {
    throw std::invalid_argument("synthetic video dimensions and fps must be non-zero");
  }
}

BgraFrame SyntheticSource::frame(uint64_t sequence) const {
  BgraFrame out;
  out.sequence = sequence;
  out.timestamp_100ns = static_cast<int64_t>(sequence * 10'000'000ULL / config_.frames_per_second);
  out.width = config_.width;
  out.height = config_.height;
  out.stride = config_.width * 4;
  out.pixels.resize(static_cast<std::size_t>(out.stride) * out.height);
  const uint32_t bar = static_cast<uint32_t>((sequence * 11) % config_.width);
  for (uint32_t y = 0; y < config_.height; ++y) {
    for (uint32_t x = 0; x < config_.width; ++x) {
      const auto i = static_cast<std::size_t>(y) * out.stride + x * 4;
      out.pixels[i + 0] = static_cast<uint8_t>((x + sequence * 3) & 0xff); // B
      out.pixels[i + 1] = static_cast<uint8_t>((y + sequence * 2) & 0xff); // G
      out.pixels[i + 2] = static_cast<uint8_t>(((x / 8) ^ (y / 8)) & 1 ? 210 : 32); // R
      if (x >= bar && x < bar + 16) out.pixels[i + 2] = 255;
      out.pixels[i + 3] = 255;
    }
  }
  return out;
}

}  // namespace exo::sender
