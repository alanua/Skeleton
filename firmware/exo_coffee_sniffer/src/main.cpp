#include <Arduino.h>
#include <driver/uart.h>
#include <esp_timer.h>
#include <cinttypes>
#include <cstdio>
#include <cstring>

#include "transport.h"

#ifndef SNIFFER_CAPTURE_BAUD
#define SNIFFER_CAPTURE_BAUD 115200
#endif
#ifndef SNIFFER_CONSOLE_BAUD
#define SNIFFER_CONSOLE_BAUD 115200
#endif
#ifndef SNIFFER_SYNTHETIC_DIAGNOSTIC
#define SNIFFER_SYNTHETIC_DIAGNOSTIC 0
#endif
#ifndef SNIFFER_TRANSPORT_MODE
#define SNIFFER_TRANSPORT_MODE 0
#endif
#if SNIFFER_TRANSPORT_MODE < 0 || SNIFFER_TRANSPORT_MODE > 2
#error "SNIFFER_TRANSPORT_MODE must be 0 (USB), 1 (WIFI), or 2 (AUTO)"
#endif
#if SNIFFER_CONSOLE_BAUD != 115200 && !defined(SNIFFER_CONSOLE_BAUD_VERIFIED)
#error "Non-default console speed requires SNIFFER_CONSOLE_BAUD_VERIFIED=1"
#endif
#if defined(SNIFFER_RX_GPIO_A) != defined(SNIFFER_RX_GPIO_B)
#error "Define both capture RX pins or neither"
#endif
#if defined(SNIFFER_RX_GPIO_A) && defined(SNIFFER_RX_GPIO_B)
#define SNIFFER_CAPTURE_ENABLED 1
#else
#define SNIFFER_CAPTURE_ENABLED 0
#endif
#if SNIFFER_SYNTHETIC_DIAGNOSTIC && SNIFFER_CAPTURE_ENABLED
#error "Synthetic mode cannot touch capture GPIO"
#endif
#if SNIFFER_CAPTURE_ENABLED
#if SNIFFER_RX_GPIO_A == SNIFFER_RX_GPIO_B
#error "Capture RX pins must differ"
#endif
#define VALID_RX(pin) (((pin)>=1&&(pin)<=2)||((pin)>=4&&(pin)<=18)||(pin)==21||((pin)>=38&&(pin)<=42)||(pin)==47)
#if !VALID_RX(SNIFFER_RX_GPIO_A) || !VALID_RX(SNIFFER_RX_GPIO_B)
#error "Capture pin is outside the conservative RX-only allow-list"
#endif
#endif

namespace {
constexpr size_t kPayloadBytes = 128;
constexpr size_t kQueueDepth = 24;
constexpr size_t kLineBytes = 640;
constexpr uint32_t kHeartbeatMs = 2000;

struct Record {
  char type;  // C capture, L loss, S status, T transport state
  char channel;
  uint64_t seq;
  int64_t timeUs;
  uint32_t lost;
  uint16_t length;
  uint8_t bytes[kPayloadBytes];
  char reason[32];
};
struct Channel {
  char name;
  uint64_t nextSeq;
  uint32_t lost;
#if SNIFFER_CAPTURE_ENABLED
  uart_port_t uart;
  QueueHandle_t events;
#endif
};

Record queue[kQueueDepth]{};
size_t head = 0, tail = 0, count = 0;
Channel channels[2] = {
#if SNIFFER_CAPTURE_ENABLED
    {'A', 0, 0, UART_NUM_1, nullptr}, {'B', 0, 0, UART_NUM_2, nullptr}
#else
    {'A', 0, 0}, {'B', 0, 0}
#endif
};
CaptureTransport transport(static_cast<TransportMode>(SNIFFER_TRANSPORT_MODE));
uint8_t fairChannel = 0;
uint32_t lastHeartbeat = 0;
uint64_t sessionId = 0;

bool enqueue(const Record &record) {
  if (count == kQueueDepth) return false;
  queue[tail] = record;
  tail = (tail + 1) % kQueueDepth;
  ++count;
  return true;
}
void loss(Channel &channel, const char *reason) {
  ++channel.lost;
  Record record{'L', channel.name, channel.nextSeq++, esp_timer_get_time(), channel.lost};
  std::snprintf(record.reason, sizeof(record.reason), "%s", reason);
  enqueue(record);  // Counters expose a gap if even the loss record cannot be queued.
}
void capture(Channel &channel, const uint8_t *bytes, size_t length) {
  Record record{'C', channel.name, channel.nextSeq++, esp_timer_get_time(), channel.lost,
                static_cast<uint16_t>(length)};
  std::memcpy(record.bytes, bytes, length);
  if (!enqueue(record)) loss(channel, "output_backpressure");
}
void status(char type, const char *reason) {
  Record record{};
  record.type = type;
  std::snprintf(record.reason, sizeof(record.reason), "%s", reason);
  enqueue(record);
}

#if SNIFFER_CAPTURE_ENABLED
void configure(Channel &channel, int rx) {
  const uart_config_t config{SNIFFER_CAPTURE_BAUD, UART_DATA_8_BITS, UART_PARITY_DISABLE,
                             UART_STOP_BITS_1, UART_HW_FLOWCTRL_DISABLE, 0, UART_SCLK_DEFAULT};
  ESP_ERROR_CHECK(uart_param_config(channel.uart, &config));
  ESP_ERROR_CHECK(uart_set_pin(channel.uart, UART_PIN_NO_CHANGE, rx,
                               UART_PIN_NO_CHANGE, UART_PIN_NO_CHANGE));
  ESP_ERROR_CHECK(uart_driver_install(channel.uart, 2048, 0, 20, &channel.events, 0));
}
void serviceUart(Channel &channel) {
  uart_event_t event{};
  if (xQueueReceive(channel.events, &event, 0) != pdTRUE) return;
  if (event.type == UART_DATA) {
    size_t remaining = event.size;
    uint8_t data[kPayloadBytes];
    while (remaining) {
      const size_t wanted = min(remaining, sizeof(data));
      const int read = uart_read_bytes(channel.uart, data, wanted, 0);
      if (read <= 0) { loss(channel, "uart_read_short"); break; }
      capture(channel, data, read);
      remaining -= read;
    }
  } else {
    const char *reason = event.type == UART_FIFO_OVF ? "uart_fifo_overrun" :
                         event.type == UART_BUFFER_FULL ? "uart_ring_overflow" :
                         event.type == UART_FRAME_ERR ? "framing_error" : "uart_error";
    loss(channel, reason);
    if (event.type == UART_FIFO_OVF || event.type == UART_BUFFER_FULL) {
      uart_flush_input(channel.uart);
      xQueueReset(channel.events);
    }
  }
}
#endif

void serviceOutput() {
  if (!count) return;
  const Record &r = queue[head];
  char line[kLineBytes];
  int used = 0;
  if (r.type == 'S') {
    used = std::snprintf(line, sizeof(line),
      "{\"type\":\"%s\",\"protocol\":\"EXO_COFFEE_SNIFFER_V2\",\"version\":2,"
      "\"session\":\"%016" PRIX64 "\",\"transport\":\"%s\",\"transport_generation\":%" PRIu32
      ",\"capture_enabled\":%s,\"synthetic\":%s,\"capture_baud\":%d,\"console_baud\":%d}\n",
      r.reason, sessionId, transportName(transport.active()), transport.generation(),
      SNIFFER_CAPTURE_ENABLED ? "true" : "false", SNIFFER_SYNTHETIC_DIAGNOSTIC ? "true" : "false",
      SNIFFER_CAPTURE_BAUD, SNIFFER_CONSOLE_BAUD);
  } else if (r.type == 'T') {
    used = std::snprintf(line, sizeof(line),
      "{\"type\":\"TRANSPORT\",\"session\":\"%016" PRIX64 "\",\"transport\":\"%s\","
      "\"transport_generation\":%" PRIu32 ",\"reason\":\"%s\",\"synthetic\":%s}\n",
      sessionId, transportName(transport.active()), transport.generation(), r.reason,
      SNIFFER_SYNTHETIC_DIAGNOSTIC ? "true" : "false");
  } else if (r.type == 'L') {
    used = std::snprintf(line, sizeof(line),
      "{\"type\":\"LOSS\",\"channel\":\"%c\",\"seq\":%" PRIu64 ",\"t_us\":%" PRId64
      ",\"lost_events\":%" PRIu32 ",\"reason\":\"%s\",\"session\":\"%016" PRIX64
      "\",\"transport\":\"%s\",\"synthetic\":false}\n",
      r.channel, r.seq, r.timeUs, r.lost, r.reason, sessionId, transportName(transport.active()));
  } else {
    used = std::snprintf(line, sizeof(line),
      "{\"type\":\"CAPTURE\",\"channel\":\"%c\",\"direction\":\"RX\",\"seq\":%" PRIu64
      ",\"t_us\":%" PRId64 ",\"len\":%u,\"data\":\"", r.channel, r.seq, r.timeUs, r.length);
    for (uint16_t i = 0; i < r.length && used + 2 < static_cast<int>(sizeof(line)); ++i)
      used += std::snprintf(line + used, sizeof(line) - used, "%02X", r.bytes[i]);
    used += std::snprintf(line + used, sizeof(line) - used,
      "\",\"lost_events\":%" PRIu32 ",\"session\":\"%016" PRIX64
      "\",\"transport\":\"%s\",\"transport_generation\":%" PRIu32 ",\"synthetic\":%s}\n",
      r.lost, sessionId, transportName(transport.active()), transport.generation(),
      SNIFFER_SYNTHETIC_DIAGNOSTIC ? "true" : "false");
  }
  if (used > 0 && used < static_cast<int>(sizeof(line)) && transport.writeLine(line, used)) {
    head = (head + 1) % kQueueDepth;
    --count;
  }
}
}  // namespace

void setup() {
  Serial.begin(SNIFFER_CONSOLE_BAUD);
  sessionId = (static_cast<uint64_t>(esp_random()) << 32) | esp_random();
#if SNIFFER_CAPTURE_ENABLED
  configure(channels[0], SNIFFER_RX_GPIO_A);
  configure(channels[1], SNIFFER_RX_GPIO_B);
#endif
  transport.begin();
  status('S', "HELLO");
  lastHeartbeat = millis();
}

void loop() {
  transport.service();
  char transition[32];
  if (transport.takeTransition(transition, sizeof(transition))) status('T', transition);
#if SNIFFER_CAPTURE_ENABLED
  serviceUart(channels[fairChannel]);
#endif
  fairChannel ^= 1U;
#if SNIFFER_SYNTHETIC_DIAGNOSTIC
  static uint32_t nextSynthetic = 0;
  if (millis() - nextSynthetic >= 250) {
    nextSynthetic = millis();
    const uint8_t data[] = {0x00, fairChannel, 0x7F, 0x80, 0xFF};
    capture(channels[fairChannel], data, sizeof(data));
  }
#endif
  serviceOutput();
  if (millis() - lastHeartbeat >= kHeartbeatMs) {
    lastHeartbeat += kHeartbeatMs;
    status('S', "HEARTBEAT");
  }
  delay(0);
}
