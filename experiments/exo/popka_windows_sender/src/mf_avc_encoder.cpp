#ifdef _WIN32
#define NOMINMAX
#include "sender/encoder.h"

#include <mfapi.h>
#include <mferror.h>
#include <mfidl.h>
#include <mftransform.h>
#include <strmif.h>
#include <codecapi.h>
#include <wrl/client.h>

#include <algorithm>
#include <sstream>
#include <iostream>
#include <stdexcept>

using Microsoft::WRL::ComPtr;

namespace exo::sender {
namespace {

void checked(HRESULT hr, const char* operation) {
  if (FAILED(hr)) {
    std::ostringstream message;
    message << operation << " failed (HRESULT 0x" << std::hex << static_cast<unsigned long>(hr) << ')';
    throw std::runtime_error(message.str());
  }
}

ComPtr<IMFMediaType> input_type(const VideoConfig& c) {
  ComPtr<IMFMediaType> type;
  checked(MFCreateMediaType(&type), "MFCreateMediaType(input)");
  checked(type->SetGUID(MF_MT_MAJOR_TYPE, MFMediaType_Video), "input major type");
  checked(type->SetGUID(MF_MT_SUBTYPE, MFVideoFormat_NV12), "input subtype");
  checked(MFSetAttributeSize(type.Get(), MF_MT_FRAME_SIZE, c.width, c.height), "input frame size");
  checked(MFSetAttributeRatio(type.Get(), MF_MT_FRAME_RATE, c.frames_per_second, 1), "input frame rate");
  checked(MFSetAttributeRatio(type.Get(), MF_MT_PIXEL_ASPECT_RATIO, 1, 1), "input aspect ratio");
  checked(type->SetUINT32(MF_MT_INTERLACE_MODE, MFVideoInterlace_Progressive), "input progressive");
  return type;
}

ComPtr<IMFMediaType> output_type(const VideoConfig& c) {
  ComPtr<IMFMediaType> type;
  checked(MFCreateMediaType(&type), "MFCreateMediaType(output)");
  checked(type->SetGUID(MF_MT_MAJOR_TYPE, MFMediaType_Video), "output major type");
  checked(type->SetGUID(MF_MT_SUBTYPE, MFVideoFormat_H264), "output subtype");
  checked(MFSetAttributeSize(type.Get(), MF_MT_FRAME_SIZE, c.width, c.height), "output frame size");
  checked(MFSetAttributeRatio(type.Get(), MF_MT_FRAME_RATE, c.frames_per_second, 1), "output frame rate");
  checked(MFSetAttributeRatio(type.Get(), MF_MT_PIXEL_ASPECT_RATIO, 1, 1), "output aspect ratio");
  checked(type->SetUINT32(MF_MT_INTERLACE_MODE, MFVideoInterlace_Progressive), "output progressive");
  checked(type->SetUINT32(MF_MT_AVG_BITRATE, c.bitrate), "output bitrate");
  checked(type->SetUINT32(MF_MT_MPEG2_PROFILE, eAVEncH264VProfile_Main), "output AVC Main profile");
  checked(type->SetUINT32(MF_MT_MPEG2_LEVEL, 41), "output AVC level 4.1");
  return type;
}

class MfEncoder final : public AvcEncoder {
 public:
  MfEncoder(const VideoConfig& config, ComPtr<IMFTransform> transform, EncoderCapability capability)
      : config_(config), transform_(std::move(transform)), capability_(std::move(capability)) {
    ComPtr<IMFAttributes> attrs;
    UINT32 async = FALSE;
    if (SUCCEEDED(transform_->GetAttributes(&attrs)) && SUCCEEDED(attrs->GetUINT32(MF_TRANSFORM_ASYNC, &async)) && async)
      throw std::runtime_error("asynchronous MFT requires an event-driven encoder adapter");
    checked(transform_->SetOutputType(0, output_type(config_).Get(), 0), "set encoder output type");
    checked(transform_->SetInputType(0, input_type(config_).Get(), 0), "set encoder input type");
    ComPtr<ICodecAPI> codec_api;
    if (SUCCEEDED(transform_.As(&codec_api))) {
      VARIANT gop{}; gop.vt = VT_UI4; gop.ulVal = config_.keyframe_interval_frames;
      capability_.implementation_name += SUCCEEDED(codec_api->SetValue(&CODECAPI_AVEncMPVGOPSize, &gop))
          ? "; GOP configured" : "; GOP control unsupported";
      VARIANT rate{}; rate.vt = VT_UI4; rate.ulVal = eAVEncCommonRateControlMode_CBR;
      capability_.implementation_name += SUCCEEDED(codec_api->SetValue(&CODECAPI_AVEncCommonRateControlMode, &rate))
          ? "; CBR configured" : "; CBR control unsupported";
      VARIANT latency{}; latency.vt = VT_BOOL; latency.boolVal = VARIANT_TRUE;
      capability_.implementation_name += SUCCEEDED(codec_api->SetValue(&CODECAPI_AVLowLatencyMode, &latency))
          ? "; low-latency configured" : "; low-latency control unsupported";
    } else {
      capability_.implementation_name += "; ICodecAPI unavailable";
    }
    // Fresh transform has no queued samples to flush before streaming.
    checked(transform_->ProcessMessage(MFT_MESSAGE_NOTIFY_BEGIN_STREAMING, 0), "begin streaming");
    checked(transform_->ProcessMessage(MFT_MESSAGE_NOTIFY_START_OF_STREAM, 0), "start stream");
  }

  ~MfEncoder() override {
    if (transform_) {
      transform_->ProcessMessage(MFT_MESSAGE_NOTIFY_END_OF_STREAM, 0);
      transform_->ProcessMessage(MFT_MESSAGE_NOTIFY_END_STREAMING, 0);
    }
    MFShutdown();
  }

  const EncoderCapability& capability() const override { return capability_; }

  std::optional<EncodedAccessUnit> encode(const Nv12Frame& frame) override {
    ComPtr<IMFMediaBuffer> buffer;
    checked(MFCreateMemoryBuffer(static_cast<DWORD>(frame.bytes.size()), &buffer), "create input buffer");
    BYTE* destination = nullptr;
    checked(buffer->Lock(&destination, nullptr, nullptr), "lock input buffer");
    std::copy(frame.bytes.begin(), frame.bytes.end(), destination);
    buffer->Unlock();
    checked(buffer->SetCurrentLength(static_cast<DWORD>(frame.bytes.size())), "set input length");
    ComPtr<IMFSample> sample;
    checked(MFCreateSample(&sample), "create input sample");
    checked(sample->AddBuffer(buffer.Get()), "attach input buffer");
    checked(sample->SetSampleTime(frame.timestamp_100ns), "set sample timestamp");
    checked(sample->SetSampleDuration(10'000'000LL / config_.frames_per_second), "set sample duration");
    const HRESULT input_result = transform_->ProcessInput(0, sample.Get(), 0);
    if (input_result == MF_E_NOTACCEPTING) {
      auto pending = take_output();
      checked(transform_->ProcessInput(0, sample.Get(), 0), "submit input after draining");
      if (pending) return pending;
    } else {
      checked(input_result, "submit encoder input");
    }
    next_sequence_ = frame.sequence;
    return take_output();
  }

  std::optional<EncodedAccessUnit> drain() override {
    if (!draining_) {
      checked(transform_->ProcessMessage(MFT_MESSAGE_NOTIFY_END_OF_STREAM, 0), "end encoder input");
      checked(transform_->ProcessMessage(MFT_MESSAGE_COMMAND_DRAIN, 0), "drain encoder");
      draining_ = true;
    }
    return take_output();
  }

 private:
  std::optional<EncodedAccessUnit> take_output() {
    MFT_OUTPUT_STREAM_INFO info{};
    checked(transform_->GetOutputStreamInfo(0, &info), "get output stream info");
    ComPtr<IMFSample> sample;
    checked(MFCreateSample(&sample), "create output sample");
    ComPtr<IMFMediaBuffer> buffer;
    const DWORD capacity = info.cbSize ? info.cbSize : config_.width * config_.height;
    checked(MFCreateMemoryBuffer(capacity, &buffer), "create output buffer");
    checked(sample->AddBuffer(buffer.Get()), "attach output buffer");
    MFT_OUTPUT_DATA_BUFFER output{0, sample.Get(), 0, nullptr};
    DWORD status = 0;
    const HRESULT hr = transform_->ProcessOutput(0, 1, &output, &status);
    if (output.pEvents) output.pEvents->Release();
    if (hr == MF_E_TRANSFORM_NEED_MORE_INPUT) return std::nullopt;
    if (hr == MF_E_TRANSFORM_STREAM_CHANGE) {
      checked(transform_->SetOutputType(0, output_type(config_).Get(), 0), "accept output stream change");
      return take_output();
    }
    checked(hr, "read encoder output");
    ComPtr<IMFMediaBuffer> contiguous;
    checked(sample->ConvertToContiguousBuffer(&contiguous), "make output contiguous");
    BYTE* data = nullptr; DWORD length = 0;
    checked(contiguous->Lock(&data, nullptr, &length), "lock output buffer");
    EncodedAccessUnit unit;
    unit.sequence = next_sequence_;
    LONGLONG time = 0;
    if (SUCCEEDED(sample->GetSampleTime(&time))) unit.timestamp_100ns = time;
    UINT32 clean = FALSE;
    unit.keyframe = SUCCEEDED(sample->GetUINT32(MFSampleExtension_CleanPoint, &clean)) && clean;
    unit.bytes.assign(data, data + length);
    contiguous->Unlock();
    return unit;
  }

  VideoConfig config_;
  ComPtr<IMFTransform> transform_;
  EncoderCapability capability_;
  uint64_t next_sequence_ = 0;
  bool draining_ = false;
};

std::pair<ComPtr<IMFTransform>, EncoderCapability> activate_encoder(bool hardware) {
  MFT_REGISTER_TYPE_INFO input{MFMediaType_Video, MFVideoFormat_NV12};
  MFT_REGISTER_TYPE_INFO output{MFMediaType_Video, MFVideoFormat_H264};
  IMFActivate** activates = nullptr;
  UINT32 count = 0;
  const UINT32 flags = MFT_ENUM_FLAG_SORTANDFILTER | (hardware ? MFT_ENUM_FLAG_HARDWARE : MFT_ENUM_FLAG_SYNCMFT);
  checked(MFTEnumEx(MFT_CATEGORY_VIDEO_ENCODER, flags, &input, &output, &activates, &count), "enumerate AVC encoders");
  if (!count) {
    CoTaskMemFree(activates);
    throw std::runtime_error(hardware ? "no hardware Media Foundation AVC encoder" : "no software Media Foundation AVC encoder");
  }
  ComPtr<IMFTransform> transform;
  HRESULT hr = activates[0]->ActivateObject(IID_PPV_ARGS(&transform));
  WCHAR* name = nullptr; UINT32 name_length = 0;
  activates[0]->GetAllocatedString(MFT_FRIENDLY_NAME_Attribute, &name, &name_length);
  std::string implementation = hardware ? "Media Foundation hardware MFT" : "Media Foundation software MFT fallback";
  if (name) { implementation += " (registered encoder selected)"; CoTaskMemFree(name); }
  for (UINT32 i = 0; i < count; ++i) activates[i]->Release();
  CoTaskMemFree(activates);
  checked(hr, "activate AVC encoder");
  return {transform, {implementation, hardware}};
}

}  // namespace

std::unique_ptr<AvcEncoder> make_media_foundation_avc_encoder(const VideoConfig& config) {
  checked(MFStartup(MF_VERSION, MFSTARTUP_FULL), "MFStartup");
  try {
    try {
      auto [transform, capability] = activate_encoder(true);
      return std::make_unique<MfEncoder>(config, std::move(transform), std::move(capability));
    } catch (const std::exception& e) {
      std::cerr << "hardware MFT unavailable: " << e.what() << "\n";
      auto [transform, capability] = activate_encoder(false);
      return std::make_unique<MfEncoder>(config, std::move(transform), std::move(capability));
    }
  } catch (...) {
    MFShutdown();
    throw;
  }
}

}  // namespace exo::sender
#endif
