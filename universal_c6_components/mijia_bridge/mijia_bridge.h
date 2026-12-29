#pragma once
#include "protocol.h"
#include "esphome/core/component.h"
#include "esphome/components/uart/uart.h"
#include "esphome/components/text_sensor/text_sensor.h"
#include "esphome/components/binary_sensor/binary_sensor.h"
#include "../appliance_auto/appliance_auto.h"

namespace esphome::mijia_bridge {
class MijiaBridge : public Component, public uart::UARTDevice {
 public:
  void setup() override;
  void loop() override;
  void dump_config() override;
  float get_setup_priority() const override { return setup_priority::DATA; }
  void set_appliance(appliance_auto::ApplianceAuto *value) { appliance_ = value; }
  void set_address(uint8_t value) { address_ = value; parser_.set_address(value); }
  void set_poll_interval(uint32_t value) { poll_interval_ = value; }
  void set_dehumidifier_power_only(bool value) { dehumidifier_power_only_ = value; }
  void set_dehumidifier_fan_control(bool value) { dehumidifier_fan_control_ = value; }
  void set_status_sensor(text_sensor::TextSensor *value) { status_sensor_ = value; }
  void set_connected_sensor(binary_sensor::BinarySensor *value) { connected_sensor_ = value; }
  void start_pairing() { pairing_requested_ = true; }
 protected:
  void receive_(uint32_t now);
  void handle_reply_(const Reply &reply, uint32_t now);
  void poll_(uint32_t now);
  void publish_connection_(bool connected);
  void publish_status_(const char *status);
  appliance_auto::ApplianceAuto *appliance_{};
  text_sensor::TextSensor *status_sensor_{};
  binary_sensor::BinarySensor *connected_sensor_{};
  ReplyParser parser_;
  uint8_t address_{1}, network_state_{0};
  uint32_t poll_interval_{1000}, next_poll_{0}, sent_at_{0}, last_reply_{0};
  static constexpr uint32_t RESPONSE_WINDOW_MS=150, FRAME_QUIET_MS=5;
  uint32_t last_rx_read_{0};
  bool waiting_{false}, seen_reply_{false};
  bool dehumidifier_power_only_{true}, pairing_requested_{false}, connected_{false};
  bool dehumidifier_fan_control_{false};
};
} // namespace esphome::mijia_bridge
