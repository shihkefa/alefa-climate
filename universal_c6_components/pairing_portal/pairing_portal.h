#pragma once
#include "esphome/core/component.h"
#include "esphome/components/web_server_base/web_server_base.h"
#include "esphome/components/matter/matter_component.h"
#include "boot_actions.h"
#include "mqtt_bridge.h"
#include <atomic>
#include <cmath>
#include <string>

namespace esphome::pairing_portal {
class PairingPortal : public Component, public AsyncWebHandler {
 public:
  PairingPortal(web_server_base::WebServerBase *base, matter::MatterComponent *matter)
      : base_(base), matter_(matter) {}
  float get_setup_priority() const override { return setup_priority::AFTER_CONNECTION - 4.0f; }
  void setup() override;
  void loop() override;
  bool canHandle(AsyncWebServerRequest *request) const override;
  void handleRequest(AsyncWebServerRequest *request) override;
  void on_shutdown() override { mqtt_.shutdown(); }
  Action button_edge(bool down);
  void open_setup(); // physical button; never erases network credentials
 protected:
  std::atomic<bool> profile_valid_{false};
  std::atomic<bool> ap_live_{false}, scan_requested_{false};
  uint32_t scan_at_{0}, dns_retry_{0};
  int dns_fd_{-1};
  void service_ap_();
  void service_recovery_();
  bool pairing_visible_() const;
  void render_qr_();
  web_server_base::WebServerBase *base_;
  matter::MatterComponent *matter_;
  std::string csrf_, svg_, hostname_;
  std::atomic<bool> qr_ready_{false}, wifi_connected_{false}, resetting_{false};
  BootActions boot_;
  MqttBridge mqtt_;
  uint32_t startup_at_{0}, idle_at_{0}, rescue_tick_{0};
  bool ap_ready_{false};
  bool station_at_open_{false};  // Manual setup on a live STA lasts until the next reconnect or idle timeout.
  uint8_t missing_ap_ticks_{0};
  bool fallback_pending_{false}, requested_{false}, idle_{false}, rescue_error_{false};
  void save_mqtt_(AsyncWebServerRequest *request);

};
} // namespace esphome::pairing_portal
