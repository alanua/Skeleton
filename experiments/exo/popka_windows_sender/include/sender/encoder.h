#pragma once

#include "sender/frame.h"

#include <memory>
#include <optional>
#include <string>

namespace exo::sender {

struct EncoderCapability {
  std::string implementation_name;
  bool hardware_accelerated = false;
  std::string codec = "H.264/AVC";
  std::string profile = "Main";
  std::string pixel_format = "NV12";
};

class AvcEncoder {
 public:
  virtual ~AvcEncoder() = default;
  virtual const EncoderCapability& capability() const = 0;
  virtual std::optional<EncodedAccessUnit> encode(const Nv12Frame& frame) = 0;
  virtual std::optional<EncodedAccessUnit> drain() = 0;
};

// Windows Media Foundation: tries a hardware MFT first, then an explicitly
// reported software MFT. Throws with an actionable diagnostic if neither works.
std::unique_ptr<AvcEncoder> make_media_foundation_avc_encoder(const VideoConfig& config);

}  // namespace exo::sender
