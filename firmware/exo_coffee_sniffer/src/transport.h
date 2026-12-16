#pragma once

#include <Arduino.h>
#include <Preferences.h>
#include <WiFiClientSecure.h>

enum class TransportMode : uint8_t { USB = 0, WIFI = 1, AUTO = 2 };
enum class ActiveTransport : uint8_t { NONE, USB, WIFI };

struct ProvisionedConfig {
  char ssid[33];
  char password[65];
  char host[254];
  uint16_t port;
  char credential[129];
  char trustAnchor[2049];
  bool valid;
};

class CaptureTransport {
 public:
  explicit CaptureTransport(TransportMode mode);
  void begin();
  void service();
  bool writeLine(const char *line, size_t length);
  ActiveTransport active() const { return active_; }
  uint32_t generation() const { return generation_; }
  bool takeTransition(char *reason, size_t capacity);

 private:
  bool loadProvisioning();
  bool connectWifi();
  void select(ActiveTransport next, const char *reason);
  TransportMode mode_;
  ActiveTransport active_ = ActiveTransport::NONE;
  ProvisionedConfig config_{};
  WiFiClientSecure client_;
  uint32_t retryAtMs_ = 0;
  uint32_t backoffMs_ = 1000;
  uint32_t generation_ = 0;
  char transition_[32]{};
};

const char *transportName(ActiveTransport transport);
