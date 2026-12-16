#include "transport.h"

#include <WiFi.h>
#include <cstring>

namespace {
constexpr uint32_t kMaxBackoffMs = 30000;

bool boundedCopy(Preferences &prefs, const char *key, char *out, size_t capacity) {
  const size_t length = prefs.getString(key, out, capacity);
  return length > 0 && length < capacity;
}
}  // namespace

CaptureTransport::CaptureTransport(TransportMode mode) : mode_(mode) {}

bool CaptureTransport::loadProvisioning() {
  Preferences prefs;
  if (!prefs.begin("exo-transport", true)) return false;
  const bool valid = prefs.getBool("valid", false) &&
                     boundedCopy(prefs, "ssid", config_.ssid, sizeof(config_.ssid)) &&
                     boundedCopy(prefs, "password", config_.password, sizeof(config_.password)) &&
                     boundedCopy(prefs, "host", config_.host, sizeof(config_.host)) &&
                     boundedCopy(prefs, "credential", config_.credential, sizeof(config_.credential)) &&
                     boundedCopy(prefs, "trust", config_.trustAnchor, sizeof(config_.trustAnchor));
  config_.port = prefs.getUShort("port", 0);
  prefs.end();
  config_.valid = valid && config_.port != 0;
  return config_.valid;
}

void CaptureTransport::begin() {
  const bool provisioned = loadProvisioning();
  if (mode_ == TransportMode::USB || !provisioned) {
    select(ActiveTransport::USB, provisioned ? "configured_usb" : "unprovisioned_usb");
    return;
  }
  WiFi.mode(WIFI_STA);
  WiFi.begin(config_.ssid, config_.password);
  retryAtMs_ = millis();
  if (mode_ == TransportMode::AUTO) select(ActiveTransport::USB, "auto_usb_start");
}

bool CaptureTransport::connectWifi() {
  if (!config_.valid || WiFi.status() != WL_CONNECTED) return false;
  client_.setCACert(config_.trustAnchor);  // Never setInsecure: invalid identity fails closed.
  client_.setTimeout(1);
  if (!client_.connect(config_.host, config_.port)) return false;
  client_.print("AUTH ");
  client_.println(config_.credential);  // TLS-only paired proof; never sent to Serial/logs.
  return client_.connected();
}

void CaptureTransport::service() {
  if (mode_ == TransportMode::USB || !config_.valid) return;
  if (client_.connected()) {
    if (active_ != ActiveTransport::WIFI) select(ActiveTransport::WIFI, "wifi_authenticated");
    backoffMs_ = 1000;
    return;
  }
  if (active_ == ActiveTransport::WIFI)
    select(mode_ == TransportMode::AUTO ? ActiveTransport::USB : ActiveTransport::NONE,
           "wifi_disconnected");
  const uint32_t now = millis();
  if (static_cast<int32_t>(now - retryAtMs_) < 0) return;
  retryAtMs_ = now + backoffMs_;
  backoffMs_ = min(backoffMs_ * 2, kMaxBackoffMs);
  connectWifi();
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
    return client_.availableForWrite() >= static_cast<int>(length) &&
           client_.write(reinterpret_cast<const uint8_t *>(line), length) == length;
  }
  return false;
}

const char *transportName(ActiveTransport transport) {
  if (transport == ActiveTransport::USB) return "USB";
  if (transport == ActiveTransport::WIFI) return "WIFI";
  return "NONE";
}
