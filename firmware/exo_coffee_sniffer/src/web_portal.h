#pragma once

#include <Arduino.h>
#include <WebServer.h>

struct PortalCapture {
  char channel;
  uint64_t sequence;
  int64_t timeUs;
  uint32_t lost;
  uint16_t length;
  uint8_t bytes[128];
  bool synthetic;
};

class WebPortal {
 public:
  void begin(bool provisioned);
  void service();
  void observe(const PortalCapture &capture);
  void discontinuity(const char *reason, uint32_t generation);
  void setCaptureEnabled(bool enabled) { captureEnabled_ = enabled; }
  bool setupActive() const { return setupActive_; }

 private:
  static constexpr size_t kHistory = 12;
  static constexpr uint32_t kSetupLifetimeMs = 5 * 60 * 1000;
  void startSetup();
  void stopSetup(const char *reason);
  void routes();
  bool authenticated(bool write);
  void page();
  void login();
  void snapshot();
  void scan();
  void configure();
  void sendJsonError(int code, const char *message);
  String randomToken(size_t bytes);
  WebServer server_{80};
  PortalCapture records_[2][kHistory]{};
  size_t heads_[2]{};
  size_t counts_[2]{};
  uint64_t packets_[2]{};
  uint64_t bytes_[2]{};
  uint32_t losses_[2]{};
  bool captureEnabled_ = false;
  bool provisioned_ = false;
  bool setupActive_ = false;
  bool pendingVerification_ = false;
  uint32_t setupDeadline_ = 0;
  uint32_t verifyDeadline_ = 0;
  uint32_t lastScan_ = 0;
  uint32_t generation_ = 0;
  char discontinuity_[48] = "boot";
  char setupPassword_[65]{};
  char setupToken_[65]{};
  char session_[33]{};
  char csrf_[33]{};
  char pendingSsid_[33]{};
  char pendingPassword_[65]{};
};
