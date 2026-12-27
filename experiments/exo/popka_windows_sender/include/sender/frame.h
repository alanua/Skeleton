#pragma once

#include <cstdint>
#include <vector>

namespace exo::sender {

struct VideoConfig {
  uint32_t width = 1280;
  uint32_t height = 800;
  uint32_t frames_per_second = 30;
  uint32_t bitrate = 6'000'000;
  uint32_t keyframe_interval_frames = 60;
};

struct BgraFrame {
  uint64_t sequence = 0;
  int64_t timestamp_100ns = 0;
  uint32_t width = 0;
  uint32_t height = 0;
  uint32_t stride = 0;
  std::vector<uint8_t> pixels;
};

struct Nv12Frame {
  uint64_t sequence = 0;
  int64_t timestamp_100ns = 0;
  uint32_t width = 0;
  uint32_t height = 0;
  std::vector<uint8_t> bytes;
};

struct EncodedAccessUnit {
  uint64_t sequence = 0;
  int64_t timestamp_100ns = 0;
  bool keyframe = false;
  std::vector<uint8_t> bytes;
};

}  // namespace exo::sender
