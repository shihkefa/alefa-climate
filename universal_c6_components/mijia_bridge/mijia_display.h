#pragma once
#include <atomic>
#include <cstdint>
#include <nvs.h>

namespace esphome::mijia_bridge {
// The 12G polling loop reads a single flag. Only the web handler writes it.
// Keep the setting outside appliance discovery, pairing and the Matter identity.
class HumidityDisplay {
 public:
  void load() {
    uint8_t value=1;
    nvs_handle_t nvs;
    if(nvs_open("alefa_display",NVS_READONLY,&nvs)==ESP_OK) {
      if(nvs_get_u8(nvs,"dh_rh",&value)!=ESP_OK || value>1)value=1;
      nvs_close(nvs);
    }
    enabled_.store(value!=0);
  }
  bool enabled() const {return enabled_.load();}
  bool save(bool enabled) {
    if(enabled==enabled_.load())return true;
    nvs_handle_t nvs;
    if(nvs_open("alefa_display",NVS_READWRITE,&nvs)!=ESP_OK)return false;
    const bool ok=nvs_set_u8(nvs,"dh_rh",enabled?1:0)==ESP_OK && nvs_commit(nvs)==ESP_OK;
    nvs_close(nvs);
    if(ok)enabled_.store(enabled);
    return ok;
  }
 private:
  std::atomic<bool> enabled_{true};
};
inline HumidityDisplay humidity_display;
} // namespace esphome::mijia_bridge
