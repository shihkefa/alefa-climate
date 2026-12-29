#include "mijia_bridge.h"
#include "mijia_display.h"
#include "esphome/core/hal.h"
#include "esphome/core/log.h"

namespace esphome::mijia_bridge {
static const char *const TAG = "mijia.bridge";
void MijiaBridge::setup() {
  humidity_display.load();
  if (connected_sensor_) connected_sensor_->publish_state(false);
  publish_status_("尚未收到模組回覆");
}
void MijiaBridge::publish_connection_(bool connected) {
  if (connected_ == connected) return;
  connected_ = connected;
  if (connected_sensor_) connected_sensor_->publish_state(connected);
}
void MijiaBridge::publish_status_(const char *status) {
  if (status_sensor_ && status_sensor_->state != status) status_sensor_->publish_state(status);
}
void MijiaBridge::handle_reply_(const Reply &reply, uint32_t now) {
  if (reply.network()) {
    if (reply.data[3] < 1 || reply.data[3] > 7) return;
    network_state_ = reply.data[3];
    static const char *const labels[]{"未知", "配網逾時", "待配網", "配網中", "已聯網", "網路異常", "斷網重連", "升級中"};
    publish_status_(labels[network_state_]);
  } else if (reply.settings()) {
    const bool ac = appliance_ && appliance_auto::is_ac(appliance_->profile());
    const bool dh = appliance_ && appliance_->profile() == Profile::TAI_DEHUM &&
                    (dehumidifier_power_only_ || dehumidifier_fan_control_);
    ESP_LOGI(TAG, "12G settings len=%u delay=%ums power=%02X target=%02X mode=%02X fan=%02X",
             unsigned(reply.size), unsigned(reply.first_at-sent_at_), reply.data[1], reply.data[2], reply.data[3], reply.data[4]);
    Control control;
    if (!decode_control(reply, !ac, control, dh && dehumidifier_fan_control_)) {
      ESP_LOGW(TAG, "Rejected invalid or unsupported AC settings"); return;
    }
    if (!control.empty() && (ac || dh) && appliance_->online()) {
      if (appliance_->request_external_control(control.power, control.mode, control.target, control.fan)) {
        ESP_LOGI(TAG, "12G command accepted; awaiting appliance readback");
      } else {
        ESP_LOGW(TAG, "12G command rejected by appliance driver");
      }
    } else if (!control.empty()) {
      ESP_LOGW(TAG, "12G command skipped: offline or unsupported appliance");
    }
    if (control.ignored_direction) {
      ESP_LOGD(TAG, "Vane angle inactive: no verified appliance angle mapping");
    }
    if (!network_state_) publish_status_("模組在線（未回報配網狀態）");
  } else if (reply.extended()) {
    // v0.8 defines these fields but not their mapping to TaiSEIA/S21/CN105/X50.
    // Do not repurpose service IDs or change unsupported appliance features.
    for (size_t i = 3; i < 7; ++i) if (reply.data[i] != 0 && reply.data[i] != 1 && reply.data[i] != UNCHANGED) return;
    ESP_LOGD(TAG, "Extension settings inactive: no verified appliance mapping");
    if (!network_state_) publish_status_("模組在線（未回報配網狀態）");
  } else return;
  seen_reply_ = true; last_reply_ = now; publish_connection_(true);
}
void MijiaBridge::receive_(uint32_t now) {
  uint8_t byte;
  size_t budget = 128, received = 0;
  const auto elapsed = uint32_t(now - sent_at_);
  const auto window = std::min(RESPONSE_WINDOW_MS, poll_interval_);
  const bool accept = waiting_ && elapsed <= window;
  Reply reply;
  while (budget && available() && read_byte(&byte)) {
    --budget;
    ++received;
    if (!accept) continue;
    last_rx_read_ = now;
    if (parser_.feed(byte, reply, now)) handle_reply_(reply, now);
  }
  if (received)
    ESP_LOGI(TAG, "12G RX bytes=%u delay=%ums window=%d buffered=%u", unsigned(received), unsigned(elapsed),
             int(accept), unsigned(parser_.buffered()));
  // Do not dispatch a six-byte prefix while the UART still holds a seventh byte.
  if (waiting_ && !available() && uint32_t(now-last_rx_read_) >= FRAME_QUIET_MS &&
      parser_.finish_legacy(reply)) handle_reply_(reply, now);
  if (waiting_ && elapsed >= window && (parser_.buffered() == 0 || uint32_t(now-last_rx_read_) >= FRAME_QUIET_MS)) {
    waiting_ = false;
    parser_.reset();
  }
}
void MijiaBridge::poll_(uint32_t now) {
  uint8_t stale; size_t budget = 256;
  while (available() && budget-- && read_byte(&stale)) {}
  if (available()) { next_poll_ = now + 20; return; }
  State snapshot;
  const bool valid = appliance_ && appliance_->read_bridge_state(snapshot);
  const Profile profile = appliance_ ? appliance_->profile() : Profile::UNKNOWN;
  auto frame = status_frame(address_, profile, valid ? &snapshot : nullptr,
                            dehumidifier_power_only_, dehumidifier_fan_control_, humidity_display.enabled());
  parser_.reset();
  write_array(frame.data(), frame.size());
  if (flush() != uart::UARTFlushResult::UART_FLUSH_RESULT_SUCCESS) {
    waiting_ = false; next_poll_ = millis() + poll_interval_;
    ESP_LOGW(TAG, "UART transmit did not complete; response window not opened");
    return;
  }
  sent_at_ = millis(); waiting_ = true;
  next_poll_ = sent_at_ + poll_interval_;
}
void MijiaBridge::loop() {
  const uint32_t now = millis();
  receive_(now);
  // Silence is normal when connected and no settings changed. Presence is a
  // last-seen diagnostic, not the appliance's availability or network status.
  if (seen_reply_ && connected_ && uint32_t(now - last_reply_) > 30000)
    publish_connection_(false);
  if (pairing_requested_) {
    pairing_requested_ = false; waiting_ = false; parser_.reset();
    const auto command = pairing_frame(address_);
    write_array(command.data(), command.size());
    if (flush() != uart::UARTFlushResult::UART_FLUSH_RESULT_SUCCESS) {
      publish_status_("配網指令傳送失敗"); next_poll_ = millis() + poll_interval_;
      return;
    }
    network_state_ = 0; publish_status_("已送出配網請求"); next_poll_ = millis() + 100;
    return;
  }
  if (!waiting_ && int32_t(now - next_poll_) >= 0) poll_(now);
}
void MijiaBridge::dump_config() {
  ESP_LOGCONFIG(TAG, "Mijia AC bridge v0.8: address=%u, poll=%ums, 115200 8N1", address_, unsigned(poll_interval_));
  ESP_LOGCONFIG(TAG, "Dehumidifier: %s; state uses confirmed appliance readback",
                dehumidifier_fan_control_ ? "power and fan" : dehumidifier_power_only_ ? "power only" : "inactive");
}
} // namespace esphome::mijia_bridge

