#pragma once

#include "sender/frame.h"

#include <optional>
#include <memory>
#include <string>
#include <vector>

namespace exo::sender {

class SyntheticSource {
 public:
  explicit SyntheticSource(VideoConfig config);
  BgraFrame frame(uint64_t sequence) const;

 private:
  VideoConfig config_;
};

struct DisplayIdentity {
  uint32_t adapter_index;
  uint32_t output_index;
  std::string device_name;
  bool attached_to_desktop;
};

struct CaptureSelection {
  DisplayIdentity display;
  // Deliberately cannot be inferred. The operator must explicitly authorize the
  // exact selected output for this process invocation.
  bool operator_approved_active_capture = false;
};

class DisplayCaptureAdapter {
 public:
  virtual ~DisplayCaptureAdapter() = default;
  virtual std::vector<DisplayIdentity> enumerate() = 0;
  virtual bool connect(const CaptureSelection& selection, std::string& error) = 0;
  virtual std::optional<BgraFrame> next_frame(std::string& error) = 0;
  virtual void disconnect() noexcept = 0;
};

std::unique_ptr<DisplayCaptureAdapter> make_dxgi_display_capture();

}  // namespace exo::sender
