#pragma once

#include <cstddef>
#include <deque>
#include <mutex>
#include <optional>

namespace exo::sender {

// A live display stream should remain current instead of accumulating latency.
// When full, push() discards the oldest item and records the drop.
template <typename T>
class BoundedQueue {
 public:
  explicit BoundedQueue(std::size_t capacity) : capacity_(capacity) {}

  bool push(T item) {
    std::scoped_lock lock(mutex_);
    if (closed_ || capacity_ == 0) return false;
    if (items_.size() == capacity_) {
      items_.pop_front();
      ++dropped_;
    }
    items_.push_back(std::move(item));
    return true;
  }

  std::optional<T> try_pop() {
    std::scoped_lock lock(mutex_);
    if (items_.empty()) return std::nullopt;
    T value = std::move(items_.front());
    items_.pop_front();
    return value;
  }

  void close() {
    std::scoped_lock lock(mutex_);
    closed_ = true;
    items_.clear();
  }

  std::size_t size() const { std::scoped_lock lock(mutex_); return items_.size(); }
  uint64_t dropped() const { std::scoped_lock lock(mutex_); return dropped_; }

 private:
  const std::size_t capacity_;
  mutable std::mutex mutex_;
  std::deque<T> items_;
  uint64_t dropped_ = 0;
  bool closed_ = false;
};

}  // namespace exo::sender
