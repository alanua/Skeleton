#include "sender/bounded_queue.h"
#include "sender/nv12.h"
#include "sender/sources.h"

#include <chrono>
#include <cstdlib>
#include <iostream>

namespace {
void require(bool condition, const char* message) {
  if (!condition) { std::cerr << "FAIL: " << message << '\n'; std::exit(1); }
}
}

int main() {
  using namespace exo::sender;
  VideoConfig small{128, 80, 30, 500'000, 60};
  SyntheticSource source(small);
  const auto started = std::chrono::steady_clock::now();
  int64_t previous_timestamp = -1;
  for (uint64_t i = 0; i < 90; ++i) {
    auto bgra = source.frame(i);
    require(bgra.timestamp_100ns > previous_timestamp, "timestamps must increase");
    previous_timestamp = bgra.timestamp_100ns;
    auto nv12 = bgra_to_nv12(bgra);
    require(nv12.bytes.size() == 128U * 80U * 3U / 2U, "NV12 size must be width*height*1.5");
    require(nv12.sequence == i, "conversion must preserve sequence");
  }
  require(previous_timestamp == 89LL * 10'000'000LL / 30LL, "timestamp cadence must be exact");

  BoundedQueue<int> queue(3);
  for (int i = 0; i < 5; ++i) require(queue.push(i), "open queue accepts values");
  require(queue.dropped() == 2, "full queue drops oldest values");
  require(queue.try_pop().value() == 2, "queue retains freshest values");
  require(queue.try_pop().value() == 3, "queue order is FIFO");
  require(queue.try_pop().value() == 4, "queue retains newest value");
  require(!queue.try_pop(), "drained queue is empty");
  queue.close();
  require(!queue.push(6), "closed queue rejects values");

  const auto elapsed_us = std::chrono::duration_cast<std::chrono::microseconds>(
      std::chrono::steady_clock::now() - started).count();
  std::cout << "PASS synthetic_frames=90 target_fps=30 virtual_duration_ms=3000"
            << " processing_elapsed_us=" << elapsed_us
            << " queue_capacity=3 drops_under_overload=2\n";
}
