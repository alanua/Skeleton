#ifdef _WIN32
#define NOMINMAX
#include "sender/sources.h"

#include <d3d11.h>
#include <dxgi1_2.h>
#include <wrl/client.h>

#include <chrono>
#include <cstring>
#include <sstream>

using Microsoft::WRL::ComPtr;

namespace exo::sender {
namespace {

std::string narrow_device_name(const WCHAR* name) {
  std::string result;
  while (*name) result.push_back(*name++ <= 0x7f ? static_cast<char>(name[-1]) : '?');
  return result;
}

class DxgiDisplayCapture final : public DisplayCaptureAdapter {
 public:
  std::vector<DisplayIdentity> enumerate() override {
    std::vector<DisplayIdentity> displays;
    ComPtr<IDXGIFactory1> factory;
    if (FAILED(CreateDXGIFactory1(IID_PPV_ARGS(&factory)))) return displays;
    for (UINT ai = 0;; ++ai) {
      ComPtr<IDXGIAdapter1> adapter;
      if (factory->EnumAdapters1(ai, &adapter) == DXGI_ERROR_NOT_FOUND) break;
      for (UINT oi = 0;; ++oi) {
        ComPtr<IDXGIOutput> output;
        if (adapter->EnumOutputs(oi, &output) == DXGI_ERROR_NOT_FOUND) break;
        DXGI_OUTPUT_DESC desc{};
        if (SUCCEEDED(output->GetDesc(&desc))) {
          displays.push_back({ai, oi, narrow_device_name(desc.DeviceName), desc.AttachedToDesktop != FALSE});
        }
      }
    }
    return displays;
  }

  bool connect(const CaptureSelection& selection, std::string& error) override {
    disconnect();
    if (!selection.operator_approved_active_capture) {
      error = "active desktop capture denied: exact output requires operator approval";
      return false;
    }
    ComPtr<IDXGIFactory1> factory;
    HRESULT hr = CreateDXGIFactory1(IID_PPV_ARGS(&factory));
    if (FAILED(hr)) return fail("CreateDXGIFactory1", hr, error);
    hr = factory->EnumAdapters1(selection.display.adapter_index, &adapter_);
    if (FAILED(hr)) return fail("selected adapter unavailable", hr, error);
    ComPtr<IDXGIOutput> output;
    hr = adapter_->EnumOutputs(selection.display.output_index, &output);
    if (FAILED(hr)) return fail("selected output unavailable", hr, error);
    DXGI_OUTPUT_DESC desc{};
    output->GetDesc(&desc);
    if (narrow_device_name(desc.DeviceName) != selection.display.device_name) {
      error = "selected output identity changed since enumeration";
      return false;
    }
    UINT flags = D3D11_CREATE_DEVICE_BGRA_SUPPORT;
    D3D_FEATURE_LEVEL level{};
    hr = D3D11CreateDevice(adapter_.Get(), D3D_DRIVER_TYPE_UNKNOWN, nullptr, flags, nullptr, 0,
                           D3D11_SDK_VERSION, &device_, &level, &context_);
    if (FAILED(hr)) return fail("D3D11CreateDevice", hr, error);
    ComPtr<IDXGIOutput1> output1;
    hr = output.As(&output1);
    if (FAILED(hr)) return fail("IDXGIOutput1 unavailable", hr, error);
    hr = output1->DuplicateOutput(device_.Get(), &duplication_);
    if (FAILED(hr)) return fail("DuplicateOutput", hr, error);
    sequence_ = 0;
    started_ = std::chrono::steady_clock::now();
    return true;
  }

  std::optional<BgraFrame> next_frame(std::string& error) override {
    if (!duplication_) { error = "capture is not connected"; return std::nullopt; }
    DXGI_OUTDUPL_FRAME_INFO info{};
    ComPtr<IDXGIResource> resource;
    HRESULT hr = duplication_->AcquireNextFrame(100, &info, &resource);
    if (hr == DXGI_ERROR_WAIT_TIMEOUT) return std::nullopt;
    if (hr == DXGI_ERROR_ACCESS_LOST) { disconnect(); error = "selected display disconnected or mode changed"; return std::nullopt; }
    if (FAILED(hr)) { fail("AcquireNextFrame", hr, error); return std::nullopt; }
    struct Release { IDXGIOutputDuplication* d; ~Release() { d->ReleaseFrame(); } } release{duplication_.Get()};
    ComPtr<ID3D11Texture2D> texture;
    if (FAILED(resource.As(&texture))) { error = "captured resource is not a D3D11 texture"; return std::nullopt; }
    D3D11_TEXTURE2D_DESC desc{};
    texture->GetDesc(&desc);
    D3D11_TEXTURE2D_DESC staging_desc = desc;
    staging_desc.Usage = D3D11_USAGE_STAGING;
    staging_desc.BindFlags = 0;
    staging_desc.CPUAccessFlags = D3D11_CPU_ACCESS_READ;
    staging_desc.MiscFlags = 0;
    ComPtr<ID3D11Texture2D> staging;
    hr = device_->CreateTexture2D(&staging_desc, nullptr, &staging);
    if (FAILED(hr)) { fail("create staging texture", hr, error); return std::nullopt; }
    context_->CopyResource(staging.Get(), texture.Get());
    D3D11_MAPPED_SUBRESOURCE mapped{};
    hr = context_->Map(staging.Get(), 0, D3D11_MAP_READ, 0, &mapped);
    if (FAILED(hr)) { fail("map captured texture", hr, error); return std::nullopt; }
    BgraFrame frame;
    frame.sequence = sequence_++;
    frame.timestamp_100ns = std::chrono::duration_cast<std::chrono::nanoseconds>(
        std::chrono::steady_clock::now() - started_).count() / 100;
    frame.width = desc.Width; frame.height = desc.Height; frame.stride = desc.Width * 4;
    frame.pixels.resize(static_cast<std::size_t>(frame.stride) * frame.height);
    for (UINT y = 0; y < desc.Height; ++y) {
      std::memcpy(frame.pixels.data() + static_cast<std::size_t>(y) * frame.stride,
                  static_cast<const uint8_t*>(mapped.pData) + static_cast<std::size_t>(y) * mapped.RowPitch,
                  frame.stride);
    }
    context_->Unmap(staging.Get(), 0);
    return frame;
  }

  void disconnect() noexcept override {
    duplication_.Reset(); context_.Reset(); device_.Reset(); adapter_.Reset(); sequence_ = 0;
  }

 private:
  static bool fail(const char* operation, HRESULT hr, std::string& error) {
    std::ostringstream out; out << operation << " failed (HRESULT 0x" << std::hex << static_cast<unsigned long>(hr) << ')';
    error = out.str(); return false;
  }
  ComPtr<IDXGIAdapter1> adapter_;
  ComPtr<ID3D11Device> device_;
  ComPtr<ID3D11DeviceContext> context_;
  ComPtr<IDXGIOutputDuplication> duplication_;
  uint64_t sequence_ = 0;
  std::chrono::steady_clock::time_point started_{};
};

}  // namespace

std::unique_ptr<DisplayCaptureAdapter> make_dxgi_display_capture() {
  return std::make_unique<DxgiDisplayCapture>();
}
}  // namespace exo::sender
#endif
