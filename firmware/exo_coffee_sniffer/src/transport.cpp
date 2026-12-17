#include "transport.h"

#include <WiFi.h>
#include <cstring>

namespace {
constexpr uint32_t kMaxBackoffMs = 30000;

bool readPreferenceString(Preferences &prefs, const char *key, char *out, size_t capacity,
                          bool required) {
  if (!capacity) return false;
  memset(out, 0, capacity);
  if (!prefs.isKey(key)) return !required;
  const size_t length = prefs.getString(key, out, capacity);
  if (!length || length > capacity || out[length - 1] != '\0') return false;
  const size_t payloadLength = strnlen(out, capacity);
  return payloadLength + 1 == length && (!required || payloadLength > 0);
}
}  // namespace

bool loadSavedWifi(WifiConfig &config) {
  memset(&config, 0, sizeof(config));
  Preferences prefs;
  if (!prefs.begin("exo-wifi", true)) return false;
  const bool valid = prefs.getBool("valid", false) &&
                     readPreferenceString(prefs, "ssid", config.ssid, sizeof(config.ssid), true);
  // An empty password is valid for an open network.
  const bool passwordValid =
      readPreferenceString(prefs, "password", config.password, sizeof(config.password), false);
  prefs.end();
  config.valid = valid && passwordValid;
  return config.valid;
}

CaptureTransport::CaptureTransport(TransportMode mode) : mode_(mode) {}

bool CaptureTransport::loadTransport() {
  Preferences prefs;
  if (!prefs.begin("exo-transport", true)) return false;
  const bool valid = prefs.getBool("valid", false) &&
                     readPreferenceString(prefs, "host", config_.host, sizeof(config_.host), true) &&
                     readPreferenceString(prefs, "credential", config_.credential,
                                          sizeof(config_.credential), true) &&
                     readPreferenceString(prefs, "trust", config_.trustAnchor,
                                          sizeof(config_.trustAnchor), true);
  config_.port = prefs.getUShort("port", 0);
  prefs.end();
  config_.valid = valid && config_.port != 0;
  return config_.valid;
}

void CaptureTransport::begin() {
  const bool hasWifi = loadSavedWifi(wifi_);
  const bool hasTransport = loadTransport();
  if (hasWifi) {
    WiFi.mode(WIFI_STA);
    WiFi.begin(wifi_.ssid, wifi_.password);
  }
  if (mode_ == TransportMode::USB || !hasWifi || !hasTransport) {
    select(ActiveTransport::USB, "usb_available");
    return;
  }
  retryAtMs_ = millis();
  if (mode_ == TransportMode::AUTO) select(ActiveTransport::USB, "auto_usb_start");
}

bool CaptureTransport::connectTransport() {
  if (!wifi_.valid || !config_.valid || WiFi.status() != WL_CONNECTED) return false;
  client_.setCACert(config_.trustAnchor);
  client_.setTimeout(1);
  if (!client_.connect(config_.host, config_.port)) return false;
  client_.print("AUTH ");
  client_.println(config_.credential);
  return client_.connected();
}

void CaptureTransport::service() {
  if (mode_ == TransportMode::USB || !wifi_.valid || !config_.valid) return;
  if (client_.connected()) {
    if (active_ != ActiveTransport::WIFI) select(ActiveTransport::WIFI, "wifi_authenticated");
    backoffMs_ = 1000;
    return;
  }
  tlsWriteOffset_ = 0;
  if (active_ == ActiveTransport::WIFI)
    select(mode_ == TransportMode::AUTO ? ActiveTransport::USB : ActiveTransport::NONE,
           "wifi_disconnected");
  const uint32_t now = millis();
  if (static_cast<int32_t>(now - retryAtMs_) < 0) return;
  retryAtMs_ = now + backoffMs_;
  backoffMs_ = min(backoffMs_ * 2, kMaxBackoffMs);
  connectTransport();
}

void CaptureTransport::select(ActiveTransport next, const char *reason) {
  if (active_ == next) return;
  active_ = next;
  ++generation_;
  std::snprintf(transition_, sizeof(transition_), "%s", reason);
}

bool CaptureTransport::takeTransition(char *reason, size_t capacity) {
  if (!transition_[0]) return false;
  std::snprintf(reason, capacity, "%s", transition_);
  transition_[0] = '\0';
  return true;
}

bool CaptureTransport::writeLine(const char *line, size_t length) {
  if (active_ == ActiveTransport::USB) {
    if (Serial.availableForWrite() < static_cast<int>(length)) return false;
    return Serial.write(reinterpret_cast<const uint8_t *>(line), length) == length;
  }
  if (active_ == ActiveTransport::WIFI && client_.connected()) {
    if (tlsWriteOffset_ >= length) tlsWriteOffset_ = 0;
    const size_t written = client_.write(
        reinterpret_cast<const uint8_t *>(line) + tlsWriteOffset_, length - tlsWriteOffset_);
    tlsWriteOffset_ += written;
    if (tlsWriteOffset_ != length) return false;
    tlsWriteOffset_ = 0;
    return true;
  }
  tlsWriteOffset_ = 0;
  return false;
}

const char *transportName(ActiveTransport transport) {
  if (transport == ActiveTransport::USB) return "USB";
  if (transport == ActiveTransport::WIFI) return "WIFI";
  return "NONE";
}
