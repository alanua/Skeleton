#pragma once

#include <Arduino.h>
#include <WebServer.h>

class WebPortal {
 public:
  void begin();
  void service();
  bool setupActive() const { return setupActive_; }

 private:
  static constexpr uint32_t kSetupLifetimeMs = 5 * 60 * 1000;
  static constexpr uint32_t kVerifyLifetimeMs = 20 * 1000;
  static constexpr uint32_t kResultLifetimeMs = 2500;
  void startSetup();
  void stopSetup();
  void routes();
  bool requestFromSetupAp();
  bool authenticated(bool write);
  bool hasSessionCookie(const String &cookie) const;
  void addSecurityHeaders();
  void page();
  void login();
  void scan();
  void configure();
  void result();
  bool saveVerifiedWifi();
  void restoreStation();
  void sendJsonError(int code, const char *message);
  String randomToken(size_t bytes);
  WebServer server_{IPAddress(192, 168, 4, 1), 80};
  bool setupActive_ = false;
  bool pendingVerification_ = false;
  bool resultReady_ = false;
  bool resultSuccess_ = false;
  uint32_t setupDeadline_ = 0;
  uint32_t verifyDeadline_ = 0;
  uint32_t resultDeadline_ = 0;
  uint32_t scanStartedMs_ = 0;
  uint32_t nextScanAllowedMs_ = 0;
  char setupPassword_[65]{};
  char setupToken_[65]{};
  char session_[33]{};
  char csrf_[33]{};
  char pendingSsid_[33]{};
  char pendingPassword_[65]{};
};
