#include <Arduino.h>

#include <driver/uart.h>
#include <esp_timer.h>

#include <cinttypes>
#include <cstdint>
#include <cstdio>
#include <cstring>

#define SNIFFER_STRINGIFY_INNER(value) #value
#define SNIFFER_STRINGIFY(value) SNIFFER_STRINGIFY_INNER(value)

#ifndef SNIFFER_CAPTURE_BAUD
#define SNIFFER_CAPTURE_BAUD 115200
#endif

#ifndef SNIFFER_SYNTHETIC_DIAGNOSTIC
#define SNIFFER_SYNTHETIC_DIAGNOSTIC 0
#endif

#if defined(SNIFFER_RX_GPIO_A) != defined(SNIFFER_RX_GPIO_B)
#error "Define both SNIFFER_RX_GPIO_A and SNIFFER_RX_GPIO_B, or neither"
#endif

#if defined(SNIFFER_RX_GPIO_A) && defined(SNIFFER_RX_GPIO_B)
#define SNIFFER_CAPTURE_ENABLED 1
#else
#define SNIFFER_CAPTURE_ENABLED 0
#endif

#if SNIFFER_SYNTHETIC_DIAGNOSTIC && SNIFFER_CAPTURE_ENABLED
#error "Synthetic diagnostic mode cannot be combined with UART capture"
#endif

#if SNIFFER_CAPTURE_BAUD <= 0
#error "SNIFFER_CAPTURE_BAUD must be a positive integer"
#endif

#if SNIFFER_CAPTURE_ENABLED
#if SNIFFER_RX_GPIO_A == SNIFFER_RX_GPIO_B
#error "The two capture RX GPIOs must be distinct"
#endif
// Conservative ESP32-S3 DevKitC-1 generic target allow-list. Excluded are UART0
// bridge pins 43/44, strapping pins 0/3/45/46, native USB pins 19/20,
// flash/PSRAM pins 26..37 (including octal configurations), and RGB GPIO 48.
#define SNIFFER_VALID_RX_PIN(pin)                                             \
  (((pin) >= 1 && (pin) <= 2) || ((pin) >= 4 && (pin) <= 18) || (pin) == 21 || \
   ((pin) >= 38 && (pin) <= 42) || (pin) == 47)
#if !SNIFFER_VALID_RX_PIN(SNIFFER_RX_GPIO_A)
#error "SNIFFER_RX_GPIO_A is outside the conservative RX allow-list"
#endif
#if !SNIFFER_VALID_RX_PIN(SNIFFER_RX_GPIO_B)
#error "SNIFFER_RX_GPIO_B is outside the conservative RX allow-list"
#endif
#endif

namespace {

constexpr char kDevice[] = "EXO_COFFEE_SNIFFER_V2";
constexpr uint32_t kProtocolVersion = 2;
constexpr uint32_t kHeartbeatMs = 2000;
constexpr size_t kCaptureBytes = 128;
constexpr size_t kOutputQueueDepth = 24;
constexpr size_t kLineBytes = 512;

enum class RecordKind : uint8_t { Capture, Loss, Status };

struct OutputRecord {
  RecordKind kind;
  char channel;
  uint64_t seq;
  int64_t timestampUs;
  uint32_t lostEvents;
  uint16_t length;
  char reason[24];
  uint8_t bytes[kCaptureBytes];
};

struct ChannelState {
  char name;
  uint64_t nextSeq;
  uint32_t lostEvents;
  uint64_t eventCount;
  bool pendingLoss;
  char pendingReason[24];
#if SNIFFER_CAPTURE_ENABLED
  uart_port_t port;
  QueueHandle_t uartEvents;
#endif
};

OutputRecord outputQueue[kOutputQueueDepth];
size_t outputHead = 0;
size_t outputTail = 0;
size_t outputCount = 0;
ChannelState channels[2] = {
#if SNIFFER_CAPTURE_ENABLED
    {'A', 0, 0, 0, false, {}, UART_NUM_1, nullptr},
    {'B', 0, 0, 0, false, {}, UART_NUM_2, nullptr},
#else
    {'A', 0, 0, 0, false, {}},
    {'B', 0, 0, 0, false, {}},
#endif
};
uint8_t fairChannel = 0;
uint32_t lastHeartbeatMs = 0;

bool queueRecord(const OutputRecord &record) {
  if (outputCount == kOutputQueueDepth) return false;
  outputQueue[outputTail] = record;
  outputTail = (outputTail + 1) % kOutputQueueDepth;
  ++outputCount;
  return true;
}

void noteLoss(ChannelState &channel, const char *reason) {
  ++channel.lostEvents;
  ++channel.eventCount;
  OutputRecord record{};
  record.kind = RecordKind::Loss;
  record.channel = channel.name;
  record.seq = channel.nextSeq;
  record.timestampUs = esp_timer_get_time();
  record.lostEvents = channel.lostEvents;
  std::snprintf(record.reason, sizeof(record.reason), "%s", reason);
  if (queueRecord(record)) {
    ++channel.nextSeq;
  } else {
    channel.pendingLoss = true;
    std::snprintf(channel.pendingReason, sizeof(channel.pendingReason), "%s", reason);
  }
}

void servicePendingLoss(ChannelState &channel) {
  if (!channel.pendingLoss || outputCount == kOutputQueueDepth) return;
  OutputRecord record{};
  record.kind = RecordKind::Loss;
  record.channel = channel.name;
  record.seq = channel.nextSeq++;
  record.timestampUs = esp_timer_get_time();
  record.lostEvents = channel.lostEvents;
  std::snprintf(record.reason, sizeof(record.reason), "%s", channel.pendingReason);
  if (queueRecord(record)) channel.pendingLoss = false;
}

void queueCapture(ChannelState &channel, const uint8_t *bytes, size_t length,
                  bool synthetic) {
  OutputRecord record{};
  record.kind = RecordKind::Capture;
  record.channel = channel.name;
  record.seq = channel.nextSeq++;
  record.timestampUs = esp_timer_get_time();
  record.lostEvents = channel.lostEvents;
  record.length = static_cast<uint16_t>(length);
  std::memcpy(record.bytes, bytes, length);
  if (synthetic) std::snprintf(record.reason, sizeof(record.reason), "synthetic");
  ++channel.eventCount;
  if (!queueRecord(record)) noteLoss(channel, "output_backpressure");
}

void emitStatus(const char *type) {
  OutputRecord record{};
  record.kind = RecordKind::Status;
  std::snprintf(record.reason, sizeof(record.reason), "%s", type);
  queueRecord(record);
}

void serviceConsole() {
  static char line[kLineBytes];
  static int length = 0;
  static int sent = 0;
  if (outputCount == 0 || Serial.availableForWrite() <= 0) return;
  const OutputRecord &record = outputQueue[outputHead];
  if (length == 0 && record.kind == RecordKind::Status) {
    length = std::snprintf(
        line, sizeof(line),
        "{\"type\":\"%s\",\"device\":\"%s\",\"protocol\":%" PRIu32
        ",\"capture_enabled\":%s,\"synthetic\":%s,\"firmware_build\":\"%s %s\""
        ",\"baud\":%d,\"channels\":{\"A\":{\"next_seq\":%" PRIu64
        ",\"lost_events\":%" PRIu32 ",\"events\":%" PRIu64
        "},\"B\":{\"next_seq\":%" PRIu64 ",\"lost_events\":%" PRIu32
        ",\"events\":%" PRIu64 "}}}\n",
        record.reason, kDevice, kProtocolVersion,
        SNIFFER_CAPTURE_ENABLED ? "true" : "false",
        SNIFFER_SYNTHETIC_DIAGNOSTIC ? "true" : "false", __DATE__, __TIME__,
        SNIFFER_CAPTURE_BAUD, channels[0].nextSeq, channels[0].lostEvents,
        channels[0].eventCount, channels[1].nextSeq, channels[1].lostEvents,
        channels[1].eventCount);
  } else if (length == 0 && record.kind == RecordKind::Loss) {
    length = std::snprintf(
        line, sizeof(line),
        "{\"type\":\"LOSS\",\"channel\":\"%c\",\"seq\":%" PRIu64
        ",\"t_us\":%" PRId64 ",\"lost_events\":%" PRIu32
        ",\"reason\":\"%s\",\"synthetic\":false}\n",
        record.channel, record.seq, record.timestampUs, record.lostEvents,
        record.reason);
  } else if (length == 0) {
    length = std::snprintf(
        line, sizeof(line),
        "{\"type\":\"CAPTURE\",\"channel\":\"%c\",\"seq\":%" PRIu64
        ",\"t_us\":%" PRId64 ",\"len\":%u,\"hex\":\"",
        record.channel, record.seq, record.timestampUs, record.length);
    for (uint16_t i = 0; i < record.length && length + 2 < static_cast<int>(sizeof(line)); ++i) {
      length += std::snprintf(line + length, sizeof(line) - length, "%02X", record.bytes[i]);
    }
    length += std::snprintf(
        line + length, sizeof(line) - length,
        "\",\"lost_events\":%" PRIu32 ",\"synthetic\":%s}\n",
        record.lostEvents, record.reason[0] ? "true" : "false");
  }
  if (length <= 0 || length >= static_cast<int>(sizeof(line))) {
    length = 0;
    sent = 0;
    return;
  }
  const int available = Serial.availableForWrite();
  const int remaining = length - sent;
  const int chunk = available < remaining ? available : remaining;
  if (chunk > 0) {
    sent += Serial.write(reinterpret_cast<const uint8_t *>(line + sent), chunk);
  }
  if (sent < length) return;
  outputHead = (outputHead + 1) % kOutputQueueDepth;
  --outputCount;
  length = 0;
  sent = 0;
}

#if SNIFFER_CAPTURE_ENABLED
void configureUart(ChannelState &channel, int rxPin) {
  const uart_config_t config = {
      .baud_rate = SNIFFER_CAPTURE_BAUD,
      .data_bits = UART_DATA_8_BITS,
      .parity = UART_PARITY_DISABLE,
      .stop_bits = UART_STOP_BITS_1,
      .flow_ctrl = UART_HW_FLOWCTRL_DISABLE,
      .rx_flow_ctrl_thresh = 0,
      .source_clk = UART_SCLK_DEFAULT,
  };
  ESP_ERROR_CHECK(uart_param_config(channel.port, &config));
  ESP_ERROR_CHECK(uart_set_pin(channel.port, UART_PIN_NO_CHANGE, rxPin,
                               UART_PIN_NO_CHANGE, UART_PIN_NO_CHANGE));
  ESP_ERROR_CHECK(uart_driver_install(channel.port, 2048, 0, 20,
                                      &channel.uartEvents, 0));
}

void serviceUart(ChannelState &channel) {
  uart_event_t event{};
  if (xQueueReceive(channel.uartEvents, &event, 0) != pdTRUE) return;
  if (event.type == UART_DATA) {
    size_t remaining = event.size;
    uint8_t bytes[kCaptureBytes];
    while (remaining > 0) {
      const size_t requested = remaining > sizeof(bytes) ? sizeof(bytes) : remaining;
      const int count = uart_read_bytes(channel.port, bytes, requested, 0);
      if (count <= 0) {
        noteLoss(channel, "uart_read_short");
        break;
      }
      queueCapture(channel, bytes, static_cast<size_t>(count), false);
      remaining -= static_cast<size_t>(count);
    }
  } else if (event.type == UART_FIFO_OVF) {
    noteLoss(channel, "uart_fifo_overrun");
    uart_flush_input(channel.port);
    xQueueReset(channel.uartEvents);
  } else if (event.type == UART_BUFFER_FULL) {
    noteLoss(channel, "uart_ring_overflow");
    uart_flush_input(channel.port);
    xQueueReset(channel.uartEvents);
  } else if (event.type == UART_FRAME_ERR) {
    noteLoss(channel, "framing_error");
  } else if (event.type == UART_PARITY_ERR) {
    noteLoss(channel, "parity_error");
  }
}
#endif

#if SNIFFER_SYNTHETIC_DIAGNOSTIC
void serviceSynthetic() {
  static uint32_t nextMs = 250;
  static uint8_t fixture = 0;
  const uint32_t now = millis();
  if (static_cast<int32_t>(now - nextMs) < 0) return;
  nextMs += 250;
  const uint8_t bytes[] = {0x00, fixture, 0x7F, 0x80, 0xFF};
  queueCapture(channels[fixture & 1U], bytes, sizeof(bytes), true);
  ++fixture;
}
#endif

}  // namespace

void setup() {
  Serial.begin(115200);
#if SNIFFER_CAPTURE_ENABLED
  configureUart(channels[0], SNIFFER_RX_GPIO_A);
  configureUart(channels[1], SNIFFER_RX_GPIO_B);
#endif
  emitStatus("HELLO");
  lastHeartbeatMs = millis();
}

void loop() {
  servicePendingLoss(channels[fairChannel]);
#if SNIFFER_CAPTURE_ENABLED
  serviceUart(channels[fairChannel]);
#endif
  fairChannel ^= 1U;
#if SNIFFER_SYNTHETIC_DIAGNOSTIC
  serviceSynthetic();
#endif
  serviceConsole();
  const uint32_t now = millis();
  if (now - lastHeartbeatMs >= kHeartbeatMs) {
    lastHeartbeatMs += kHeartbeatMs;
    emitStatus("HEARTBEAT");
  }
  delay(0);
}
