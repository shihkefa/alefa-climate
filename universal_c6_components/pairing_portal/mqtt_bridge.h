// D17 runtime-configured MQTT client. All network I/O lives off the UART loop.
#pragma once
#include "esphome/core/helpers.h"
#include "mqtt_settings.h"
#include "mqtt_client.h"
#include <atomic>
#include <deque>

namespace esphome::pairing_portal {
class MqttBridge {
 public:
  void setup(const std::string &hostname);
  void loop(bool wifi);
  void shutdown();
  std::string config_json(bool editable);
  std::string status_json(bool editable) const;
  enum class Save { OK, INVALID, PASSWORD_REQUIRED, STORAGE };
  Save save(const mqttcfg::Form &form);
 private:
  enum class Link { DISABLED, WAIT_WIFI, WAIT_TIME, CONNECTING, CONNECTED, DISCONNECTED, AUTH, ERROR };
  struct Pending {
    uint32_t at;
    mqttcfg::Command command;
    bool valid, ready;
  };
  // Short-held data mutex. Neither SDK calls nor appliance writes run under it.
  Mutex mutex_;
  std::string hostname_, state_;
  mqttcfg::Config desired_;
  std::deque<Pending> incoming_;
  std::deque<std::string> results_;
  std::atomic<uint32_t> revision_{0};
  std::atomic<bool> enabled_{false}, wifi_{false}, stopping_{false}, done_{false};
  std::atomic<Link> link_{Link::DISABLED};
  bool worker_started_{false}, sampled_{false};
  uint32_t sample_at_{0}, task_retry_{0};
  // Owned by worker. Path is immutable while the IDF client is running.
  esp_mqtt_client_handle_t client_{nullptr};
  std::string root_, sent_;
  uint32_t active_{0}, retry_{0}, last_sent_{0};
  bool timed_{false}, announced_{false};
  std::atomic<uint32_t> session_{0}, started_at_{0};
  uint32_t published_session_{0};
  int subscription_{-1};
  void service_();
  void dispatch_(uint32_t now);
  void disconnect_();
  bool connect_(const mqttcfg::Config &c);
  bool publish_(const char *suffix,const std::string &payload,bool retain);
  void on_event_(esp_mqtt_event_t &event);
  void drop_(Link status);
  static void worker_(void *self);
  static void event_(void *self,esp_event_base_t,int32_t,void *data);
};
} // namespace esphome::pairing_portal

