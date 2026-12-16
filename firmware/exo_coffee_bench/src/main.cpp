#include <Arduino.h>

#ifdef EXO_VERIFIED_RGB_PIN
#include <esp32-hal-rgb-led.h>
#endif

namespace {
constexpr uint32_t kHeartbeatIntervalMs = 2000;
uint32_t lastHeartbeatMs = 0;

void emitHeartbeat(uint32_t uptimeMs) {
  Serial.printf(
      "{\"type\":\"HEARTBEAT\",\"device\":\"EXO_COFFEE_BENCH_V1\","
      "\"capture_enabled\":false,\"uptime_ms\":%lu}\n",
      static_cast<unsigned long>(uptimeMs));
}
}  // namespace

void setup() {
  Serial.begin(115200);

#ifdef EXO_VERIFIED_RGB_PIN
  rgbLedWrite(EXO_VERIFIED_RGB_PIN, 0, 0, 0);
#endif

  Serial.println(
      "{\"type\":\"HELLO\",\"device\":\"EXO_COFFEE_BENCH_V1\","
      "\"capture_enabled\":false}");
  lastHeartbeatMs = millis();
}

void loop() {
  const uint32_t nowMs = millis();
  if (nowMs - lastHeartbeatMs >= kHeartbeatIntervalMs) {
    lastHeartbeatMs = nowMs;
    emitHeartbeat(nowMs);
  }
}
