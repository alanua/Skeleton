#include "sender/nv12.h"

#include <algorithm>
#include <stdexcept>

namespace exo::sender {
namespace {
uint8_t clamp(int value) { return static_cast<uint8_t>(std::clamp(value, 0, 255)); }
}

Nv12Frame bgra_to_nv12(const BgraFrame& in) {
  if ((in.width & 1) || (in.height & 1) || in.stride < in.width * 4 ||
      in.pixels.size() < static_cast<std::size_t>(in.stride) * in.height) {
    throw std::invalid_argument("BGRA input must have valid even dimensions and stride");
  }
  Nv12Frame out{in.sequence, in.timestamp_100ns, in.width, in.height, {}};
  const std::size_t y_size = static_cast<std::size_t>(in.width) * in.height;
  out.bytes.resize(y_size + y_size / 2);
  for (uint32_t y = 0; y < in.height; ++y) {
    for (uint32_t x = 0; x < in.width; ++x) {
      const auto p = static_cast<std::size_t>(y) * in.stride + x * 4;
      const int b = in.pixels[p], g = in.pixels[p + 1], r = in.pixels[p + 2];
      out.bytes[static_cast<std::size_t>(y) * in.width + x] = clamp(((66*r + 129*g + 25*b + 128) >> 8) + 16);
    }
  }
  for (uint32_t y = 0; y < in.height; y += 2) {
    for (uint32_t x = 0; x < in.width; x += 2) {
      int sum_u = 0, sum_v = 0;
      for (uint32_t dy = 0; dy < 2; ++dy) for (uint32_t dx = 0; dx < 2; ++dx) {
        const auto p = static_cast<std::size_t>(y + dy) * in.stride + (x + dx) * 4;
        const int b = in.pixels[p], g = in.pixels[p + 1], r = in.pixels[p + 2];
        sum_u += ((-38*r - 74*g + 112*b + 128) >> 8) + 128;
        sum_v += ((112*r - 94*g - 18*b + 128) >> 8) + 128;
      }
      const auto uv = y_size + static_cast<std::size_t>(y / 2) * in.width + x;
      out.bytes[uv] = clamp(sum_u / 4);
      out.bytes[uv + 1] = clamp(sum_v / 4);
    }
  }
  return out;
}
}  // namespace exo::sender
