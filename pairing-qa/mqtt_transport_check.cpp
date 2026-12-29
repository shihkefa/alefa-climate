// Host-only adapter for mqtt_runtime_check.py. Drive the production worker
// and main loop in deterministic time slices. Only TCP framing, NVS, the
// appliance, and ESP-IDF/FreeRTOS services are simulated.
#include <cassert>
#include <cstring>
#include <mutex>
#include <string>
#include "mqtt_state.h"
#include "mqtt_settings.h"

void fixture_connack();
void fixture_suback();
void fixture_message(const std::string &, const std::string &, bool);
#include "mqtt_socket_fixture.h"
#ifdef ERROR
#undef ERROR  // wingdi.h conflicts with MqttBridge::Link::ERROR
#endif

using Mutex = std::mutex;
using LockGuard = std::lock_guard<Mutex>;
constexpr auto ESPHOME_PROJECT_VERSION = "host-test";
constexpr int ESP_OK = 0, ESP_FAIL = -1, ESP_ERR_NVS_NOT_FOUND = 1;
constexpr int NVS_READONLY = 0, NVS_READWRITE = 1;
using nvs_handle_t = int;
static std::string blob;
int nvs_open(const char *ns, int, int *h) {
  assert(std::string(ns) == "alefa-mqtt");
  *h = 1;
  return ESP_OK;
}
int nvs_get_blob(int, const char *key, void *dst, size_t *len) {
  if (blob.empty()) return ESP_ERR_NVS_NOT_FOUND;
  assert(std::string(key) == "settings" && *len == blob.size());
  std::memcpy(dst, blob.data(), blob.size());
  return ESP_OK;
}
int nvs_set_blob(int, const char *key, const void *src, size_t len) {
  assert(std::string(key) == "settings");
  blob.assign(static_cast<const char *>(src), len);
  return ESP_OK;
}
int nvs_commit(int) { return ESP_OK; }
void nvs_close(int) {}
struct esp_sntp_config_t { bool wait_for_sync; };
#define ESP_NETIF_SNTP_DEFAULT_CONFIG(host) esp_sntp_config_t{}
int esp_netif_sntp_init(esp_sntp_config_t *) { std::abort(); }
void esp_netif_sntp_deinit() { std::abort(); }
void esp_crt_bundle_attach() { std::abort(); }

namespace esphome::appliance_auto {
struct SimulatedDevice {
  State state{};
  unsigned writes = 0;
  Profile profile() const { return Profile::TAI_AC; }
  bool online() const { return true; }
  bool portal_ready() const { return true; }
  bool read_bridge_state(State &out) const { out = state; return true; }
  bool mqtt_control(const std::string &key, int service, int value) {
    // A duplicate, retained or malformed command reaching the actual control
    // hook must fail this check even if it would not change the final state.
    assert(key == "power" && service == -1 && writes < 2);
    assert(value == (writes == 0 ? 1 : 0));
    ++writes;
    state.power = value;
    return true;
  }
} device;
auto *global_appliance = &device;
}  // namespace esphome::appliance_auto

static uint32_t now_ms = 100;
uint32_t millis() { return now_ms; }
constexpr int pdPASS = 1;
unsigned pdMS_TO_TICKS(unsigned ms) { return ms; }
static void (*worker)(void *);
static void *worker_arg;
int xTaskCreate(void (*fn)(void *), const char *, int, void *arg, int, void *) {
  assert(!worker);
  worker = fn;
  worker_arg = arg;
  return pdPASS;
}
void vTaskDelay(unsigned ms);
void vTaskDelete(void *) {}

enum {
  MQTT_EVENT_ANY, MQTT_EVENT_CONNECTED, MQTT_EVENT_SUBSCRIBED, MQTT_EVENT_DATA,
  MQTT_EVENT_BEFORE_CONNECT, MQTT_EVENT_DISCONNECTED, MQTT_EVENT_ERROR,
  MQTT_ERROR_TYPE_SUBSCRIBE_FAILED, MQTT_ERROR_TYPE_CONNECTION_REFUSED,
  MQTT_CONNECTION_REFUSE_BAD_USERNAME, MQTT_CONNECTION_REFUSE_NOT_AUTHORIZED,
  MQTT_TRANSPORT_OVER_SSL, MQTT_TRANSPORT_OVER_TCP, MQTT_PROTOCOL_V_3_1_1
};
using esp_event_base_t = const char *;
struct esp_mqtt_client_config_t {
  struct {
    struct { const char *hostname; int port, transport; } address;
    struct { void (*crt_bundle_attach)(); } verification;
  } broker;
  struct {
    const char *client_id, *username;
    struct { const char *password; } authentication;
  } credentials;
  struct {
    struct { const char *topic, *msg; int qos, retain; } last_will;
    int protocol_ver, keepalive;
    bool disable_clean_session;
  } session;
  struct { int timeout_ms, reconnect_timeout_ms; } network;
  struct { int priority, stack_size; } task;
  struct { int size, out_size; } buffer;
  struct { int limit; } outbox;
};
struct FakeClient {
  std::string name, username, password, will_topic, will_payload;
  void (*event)(void *, esp_event_base_t, int32_t, void *);
  void *arg;
  int subscription;
} client;
using esp_mqtt_client_handle_t = FakeClient *;
struct esp_mqtt_event_t {
  FakeClient *client;
  int event_id, msg_id, topic_len, data_len, total_data_len, current_data_offset;
  const char *topic, *data;
  bool retain, dup;
  struct Error { int error_type, connect_return_code; } *error_handle;
};
static uint16_t port;
static void emit(int event, esp_mqtt_event_t data = {}) {
  data.event_id = event;
  data.client = &client;
  client.event(client.arg, nullptr, event, &data);
}
FakeClient *esp_mqtt_client_init(const esp_mqtt_client_config_t *cfg) {
  const auto &addr = cfg->broker.address;
  assert(std::string(addr.hostname) == "127.0.0.1" && addr.port == port);
  assert(addr.transport == MQTT_TRANSPORT_OVER_TCP);
  const auto &session = cfg->session;
  assert(session.protocol_ver == MQTT_PROTOCOL_V_3_1_1 && !session.disable_clean_session);
  assert(session.last_will.qos == 1 && session.last_will.retain == 1);
  client.name = cfg->credentials.client_id;
  client.username = cfg->credentials.username;
  client.password = cfg->credentials.authentication.password;
  client.will_topic = session.last_will.topic;
  client.will_payload = session.last_will.msg;
  return &client;
}
int esp_mqtt_client_register_event(FakeClient *c, int id, decltype(client.event) fn, void *arg) {
  assert(id == MQTT_EVENT_ANY);
  c->event = fn;
  c->arg = arg;
  return ESP_OK;
}
int esp_mqtt_client_start(FakeClient *c) {
  emit(MQTT_EVENT_BEFORE_CONNECT);
  fixture_open(port);
  fixture_connect(c->name, c->username, c->password, c->will_topic, c->will_payload);
  return ESP_OK;
}
int esp_mqtt_client_subscribe_single(FakeClient *c, const char *topic, int qos) {
  fixture_subscribe(topic, qos);
  c->subscription = afw01_fixture::sub_id;
  return c->subscription;
}
int esp_mqtt_client_publish(FakeClient *, const char *topic, const char *data, int len, int qos, int retain) {
  fixture_publish(topic, std::string(data, len), qos, retain);
  return 0;
}
int esp_mqtt_client_destroy(FakeClient *) { return ESP_OK; }
void fixture_connack() { emit(MQTT_EVENT_CONNECTED); }
void fixture_suback() {
  esp_mqtt_event_t ev{};
  ev.msg_id = client.subscription;
  ev.data = "\x01";
  ev.data_len = 1;
  emit(MQTT_EVENT_SUBSCRIBED, ev);
}
void fixture_message(const std::string &topic, const std::string &value, bool retained) {
  esp_mqtt_event_t ev{};
  ev.topic = topic.data();
  ev.topic_len = int(topic.size());
  ev.data = value.data();
  ev.total_data_len = ev.data_len = int(value.size());
  ev.retain = retained;
  emit(MQTT_EVENT_DATA, ev);
}

#include "mqtt_bridge.cpp"
using esphome::pairing_portal::MqttBridge;
static MqttBridge bridge;
static bool finished;
void vTaskDelay(unsigned ms) {
  now_ms += ms;
  if (finished) return;  // Short bounded delay within shutdown().
  if (fixture_poll()) {
    bridge.loop(true);
  } else {
    emit(MQTT_EVENT_DISCONNECTED);
    finished = true;
    bridge.loop(false);
    bridge.shutdown();
  }
}
int main(int argc, char **argv) {
  assert(argc == 2);
  port = uint16_t(std::stoul(argv[1]));
  constexpr auto name = "alefa-climate-123456";
  MqttBridge writer;
  writer.setup(name);
  writer.loop(true);
  assert(!worker);
  assert(writer.save({"1", "0", "127.0.0.1", argv[1], "demo", "test-value", "0", ""}) ==
         MqttBridge::Save::OK);
  bridge.setup(name);  // Read the saved record back into a fresh instance.
  assert(bridge.config_json(true).find("test-value") == std::string::npos);
  assert(bridge.config_json(false).find("demo") == std::string::npos);
  assert(bridge.config_json(false).find("127.0.0.1") == std::string::npos);
  bridge.loop(true);
  assert(worker && worker_arg == &bridge);
  worker(worker_arg);
  assert(finished && esphome::appliance_auto::device.writes == 2);
}
