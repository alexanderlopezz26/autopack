#include <Arduino.h>
#include <WiFi.h>
#include <atomic>
#include <esp_random.h>
#include <mqtt_client.h>

#if __has_include("secrets.h")
#include "secrets.h"
#else
#include "secrets.example.h"
#endif

constexpr uint32_t debounceMs = 40;
constexpr uint32_t retryMs = 1200;
constexpr uint32_t eventLifetimeMs = 20000;
constexpr uint32_t ledPulseMs = 300;
constexpr char eventsTopic[] = "autopack/bench/" AUTOPACK_DEVICE "/events";
constexpr char ackTopic[] = "autopack/bench/" AUTOPACK_DEVICE "/acks";
constexpr char availabilityTopic[] = "autopack/bench/" AUTOPACK_DEVICE "/availability";

esp_mqtt_client_handle_t mqtt = nullptr;
std::atomic<bool> online{false};
std::atomic<uint32_t> acknowledged{0};
std::atomic<uint32_t> expectedAck{0};
char boot[17];
uint32_t sequence = 0;
uint32_t pending = 0;
uint32_t pressedAt = 0;
uint32_t lastSent = 0;
uint32_t ledAt = 0;
uint32_t lastChange = 0;
bool rawPressed = false;
bool stablePressed = false;
bool led = false;

void onMqtt(void *, esp_event_base_t, int32_t eventId, void *rawEvent) {
  auto event = static_cast<esp_mqtt_event_handle_t>(rawEvent);
  if (eventId == MQTT_EVENT_CONNECTED) {
    esp_mqtt_client_subscribe(mqtt, ackTopic, 1);
  } else if (eventId == MQTT_EVENT_SUBSCRIBED) {
    esp_mqtt_client_enqueue(mqtt, availabilityTopic, "{\"v\":1,\"online\":true}", 0, 1, 1, false);
    online = true;
  } else if (eventId == MQTT_EVENT_DISCONNECTED) {
    online = false;
  } else if (eventId == MQTT_EVENT_DATA
             && event->topic_len == sizeof(ackTopic) - 1
             && memcmp(event->topic, ackTopic, sizeof(ackTopic) - 1) == 0
             && event->current_data_offset == 0 && event->data_len == event->total_data_len) {
    const uint32_t wanted = expectedAck.load();
    if (!wanted) return;
    char expected[48];
    int size = snprintf(expected, sizeof(expected), "%s:%lu:stored", boot, (unsigned long)wanted);
    bool matches = event->data_len == size && memcmp(event->data, expected, size) == 0;
    size = snprintf(expected, sizeof(expected), "%s:%lu:duplicate", boot, (unsigned long)wanted);
    matches |= event->data_len == size && memcmp(event->data, expected, size) == 0;
    if (matches) acknowledged = wanted;
  }
}

void setup() {
  Serial.begin(115200);
  if (!AUTOPACK_CONFIGURED) {
    Serial.println("Configure and verify this board before enabling the bench.");
    return;
  }
  pinMode(AUTOPACK_BUTTON_PIN, INPUT_PULLUP);
  pinMode(AUTOPACK_LED_PIN, OUTPUT);
  digitalWrite(AUTOPACK_LED_PIN, !AUTOPACK_LED_ACTIVE);
  snprintf(boot, sizeof(boot), "%08lx%08lx", (unsigned long)esp_random(), (unsigned long)esp_random());
  rawPressed = stablePressed = digitalRead(AUTOPACK_BUTTON_PIN) == LOW;
  WiFi.mode(WIFI_STA);
  WiFi.setAutoReconnect(true);
  WiFi.begin(AUTOPACK_WIFI_SSID, AUTOPACK_WIFI_PASSWORD);

  esp_mqtt_client_config_t config{};
  config.broker.address.uri = AUTOPACK_MQTT_URI;
  config.credentials.client_id = AUTOPACK_DEVICE;
  config.credentials.username = AUTOPACK_MQTT_USER;
  config.credentials.authentication.password = AUTOPACK_MQTT_PASSWORD;
  config.session.last_will.topic = availabilityTopic;
  config.session.last_will.msg = "{\"v\":1,\"online\":false}";
  config.session.last_will.qos = 1;
  config.session.last_will.retain = 1;
  config.session.keepalive = 12;
  config.network.reconnect_timeout_ms = 2000;
  config.outbox.limit = 2048;
  mqtt = esp_mqtt_client_init(&config);
  if (mqtt) {
    esp_mqtt_client_register_event(mqtt, MQTT_EVENT_ANY, onMqtt, nullptr);
    esp_mqtt_client_start(mqtt);
  }
}

void loop() {
  if (!mqtt) {
    delay(50);
    return;
  }
  const uint32_t now = millis();
  bool pressed = digitalRead(AUTOPACK_BUTTON_PIN) == LOW;
  if (pressed != rawPressed) {
    rawPressed = pressed;
    lastChange = now;
  }
  if (pressed != stablePressed && now - lastChange >= debounceMs) {
    stablePressed = pressed;
    if (pressed && !pending && sequence < UINT32_MAX) {
      pending = ++sequence;
      expectedAck = pending;
      pressedAt = now;
      lastSent = now - retryMs;
      Serial.printf("press %s:%lu\n", boot, (unsigned long)pending);
    }
  }
  if (pending && acknowledged.load() == pending) {
    Serial.printf("application ACK %s:%lu\n", boot, (unsigned long)pending);
    expectedAck = pending = 0;
    digitalWrite(AUTOPACK_LED_PIN, AUTOPACK_LED_ACTIVE);
    led = true;
    ledAt = now;
  } else if (pending && now - pressedAt >= eventLifetimeMs) {
    Serial.println("application ACK timeout");
    expectedAck = pending = 0;
  } else if (pending && online && now - lastSent >= retryMs) {
    char payload[96];
    snprintf(payload, sizeof(payload), "{\"v\":1,\"boot\":\"%s\",\"seq\":%lu,\"kind\":\"press\"}",
             boot, (unsigned long)pending);
    esp_mqtt_client_enqueue(mqtt, eventsTopic, payload, 0, 1, 0, false);
    lastSent = now;
  }
  if (led && now - ledAt >= ledPulseMs) {
    digitalWrite(AUTOPACK_LED_PIN, !AUTOPACK_LED_ACTIVE);
    led = false;
  }
  delay(5);
}
