#include "appliance_auto.h"
#include "esphome/core/application.h"
#include "esphome/core/hal.h"
#include "esphome/core/log.h"
#include "esphome/components/uart/uart_component_esp_idf.h"
#include <app/clusters/fan-control-server/FanControlCluster.h>
#include <platform/CHIPDeviceLayer.h>
#include <nvs.h>
#include <algorithm>
#include <cstring>

namespace esphome::appliance_auto {
namespace FC = chip::app::Clusters::FanControl;
using chip::Protocols::InteractionModel::Status;
using namespace esphome::climate;
static const char *const TAG="appliance.auto";
ApplianceAuto *global_appliance=nullptr;
static ClimateMode native_mode(Mode m) {
  switch(m) {case Mode::AUTO:return CLIMATE_MODE_AUTO;case Mode::COOL:return CLIMATE_MODE_COOL;
  case Mode::HEAT:return CLIMATE_MODE_HEAT;case Mode::FAN:return CLIMATE_MODE_FAN_ONLY;
  case Mode::DRY:return CLIMATE_MODE_DRY;default:return CLIMATE_MODE_OFF;}
}
static int from_native(ClimateMode m) {
  switch(m) {case CLIMATE_MODE_AUTO:case CLIMATE_MODE_HEAT_COOL:return 1;
  case CLIMATE_MODE_COOL:return 3;case CLIMATE_MODE_HEAT:return 4;case CLIMATE_MODE_FAN_ONLY:return 7;
  case CLIMATE_MODE_DRY:return 8;default:return 0;}
}
void AutoServiceSwitch::write_state(bool state) {
  if (this->parent_ == nullptr) return;
  if (this->parent_->profile() == Profile::TAI_AC && (service_ == 14 || service_ == 16)) {
    this->parent_->request_swing(service_ == 16, state);
    return;
  }
  this->parent_->request_service(service_, service_switch_raw(parent_->profile(), service_, state));
}
void AutoServiceNumber::control(float value) {
  if (this->parent_ != nullptr && std::isfinite(value) && value >= 0)
    this->parent_->request_service(this->service_, static_cast<uint16_t>(std::lround(value)));
}
void AutoServiceSelect::control(const std::string &value) {
  if (this->parent_ == nullptr) return;
  const auto &options = this->traits.get_options();
  for (size_t i = 0; i < options.size(); i++) {
    if (options[i] == value) {
      this->parent_->request_service(this->service_, static_cast<uint16_t>(i));
      return;
    }
  }
}
ClimateTraits AutoClimate::traits() {
  ClimateTraits t;
  t.set_supported_modes({CLIMATE_MODE_OFF,CLIMATE_MODE_AUTO,CLIMATE_MODE_COOL,CLIMATE_MODE_HEAT,CLIMATE_MODE_FAN_ONLY,CLIMATE_MODE_DRY});
  t.set_supported_fan_modes({CLIMATE_FAN_AUTO,CLIMATE_FAN_LOW,CLIMATE_FAN_MEDIUM,CLIMATE_FAN_HIGH});
  if(parent_ && parent_->profile()==Profile::FUJITSU_AC) {
    t.set_supported_fan_modes({CLIMATE_FAN_AUTO,CLIMATE_FAN_QUIET,CLIMATE_FAN_LOW,CLIMATE_FAN_MEDIUM,CLIMATE_FAN_HIGH});
    const bool v=parent_->fu_supports(14),h=parent_->fu_supports(16);
    if(v&&h)t.set_supported_swing_modes({CLIMATE_SWING_OFF,CLIMATE_SWING_VERTICAL,CLIMATE_SWING_HORIZONTAL,CLIMATE_SWING_BOTH});
    else if(v)t.set_supported_swing_modes({CLIMATE_SWING_OFF,CLIMATE_SWING_VERTICAL});
    else if(h)t.set_supported_swing_modes({CLIMATE_SWING_OFF,CLIMATE_SWING_HORIZONTAL});
  }
  else if (parent_ && (parent_->profile()==Profile::X50_AC || (parent_->profile()==Profile::MHI_AC && !parent_->long_mhi())))
    t.set_supported_swing_modes({CLIMATE_SWING_OFF,CLIMATE_SWING_VERTICAL});
  else if (parent_ && (parent_->profile() == Profile::TAI_AC || parent_->profile()==Profile::MHI_AC || parent_->profile()==Profile::CN105_AC || is_gree_midea(parent_->profile())))
    t.set_supported_swing_modes({CLIMATE_SWING_OFF,CLIMATE_SWING_VERTICAL,CLIMATE_SWING_HORIZONTAL,CLIMATE_SWING_BOTH});
  t.add_feature_flags(CLIMATE_SUPPORTS_CURRENT_TEMPERATURE);
  t.set_visual_min_temperature(16); t.set_visual_max_temperature(30); t.set_visual_temperature_step(parent_ && parent_->profile()==Profile::FUJITSU_AC ? 0.5f : 1.f);
  return t;
}
void AutoClimate::control(const ClimateCall &call) {
  int fan=-1;
  if(call.get_fan_mode()) {
    switch(*call.get_fan_mode()) {case CLIMATE_FAN_LOW:fan=1;break;case CLIMATE_FAN_MEDIUM:fan=2;break;
    case CLIMATE_FAN_HIGH:fan=3;break;case CLIMATE_FAN_AUTO:fan=0;break;case CLIMATE_FAN_QUIET:fan=4;break;default:return;}
  }
  parent_->request_climate(call.get_mode() ? from_native(*call.get_mode()) : -1,
                           call.get_target_temperature().value_or(NAN),fan);
  if (call.get_swing_mode() && (parent_->profile()==Profile::FUJITSU_AC || parent_->profile() == Profile::TAI_AC || parent_->profile()==Profile::MHI_AC || parent_->profile()==Profile::CN105_AC || parent_->profile()==Profile::X50_AC || is_gree_midea(parent_->profile()))) {
    const auto swing = *call.get_swing_mode();
    parent_->request_swing(false, swing == CLIMATE_SWING_VERTICAL || swing == CLIMATE_SWING_BOTH);
    parent_->request_swing(true, swing == CLIMATE_SWING_HORIZONTAL || swing == CLIMATE_SWING_BOTH);
  }
}
void AutoFan::control(const fan::FanCall &call) {
  if(call.get_state() && !*call.get_state()) { parent_->request_fan(0); return; }
  if(call.get_speed()) parent_->request_fan(*call.get_speed());
  else if(call.get_state() && *call.get_state()) parent_->request_fan(1);
}
ApplianceAuto::ApplianceAuto() : FC::Delegate(4) { global_appliance=this; }
bool ApplianceAuto::save_apple_fan_compat(bool enabled) {
  if (!is_ac(profile()) || !portal_ready()) return false;
  if (enabled == apple_fan_compat()) return true;
  nvs_handle_t h;
  if (nvs_open("alefa_display", NVS_READWRITE, &h) != ESP_OK) return false;
  const bool ok = nvs_set_u8(h, "ac_slider", enabled ? 1 : 0) == ESP_OK && nvs_commit(h) == ESP_OK;
  nvs_close(h);
  if (ok) apple_fan_compat_.store(enabled);
  return ok;
}
void ApplianceAuto::setup() {
  nvs_handle_t h;
  uint8_t slider = 1;
  if (nvs_open("alefa_display", NVS_READONLY, &h) == ESP_OK) {
    if (nvs_get_u8(h, "ac_slider", &slider) == ESP_OK && slider <= 1)
      apple_fan_compat_.store(slider != 0);
    nvs_close(h);
  }
  if(nvs_open("alefa-auto",NVS_READONLY,&h)==ESP_OK) {
    size_t len=sizeof(stored_); StoredProfile p{};
    if(nvs_get_blob(h,"profile",&p,&len)==ESP_OK && len==sizeof(p) && p.magic==stored_.magic &&
       p.type>=Profile::TAI_AC && p.type<=Profile::MIDEA_AC && p.inverted<=1 &&
       (!is_gree_midea(p.type) || !p.inverted) && p.brand[39]==0 && p.model[39]==0)
      stored_=p;
    nvs_close(h);
  }
  // Hide the inactive native entity before API/mdns setup. No runtime type swaps.
  climate_->set_internal(!is_ac(profile()));
  fan_->apply_profile(profile());
  if (ac_fan_ != nullptr) ac_fan_->apply_profile(profile());
  for (auto *entity : service_switches_) {
    entity->apply_profile(profile());
    const auto id=entity->service_id();
    if(entity->ac_switch() && (fu_supports(id) || (is_gree_midea(profile()) && (id==14 || id==16))))
      entity->set_internal(false);
  }
  for (auto *entity : service_numbers_) entity->apply_profile(profile());
  for (auto *entity : service_binary_sensors_) entity->apply_profile(profile());
  for (auto *entity : service_selects_) entity->apply_profile(profile());
  for (auto *entity : service_sensors_) entity->apply_profile(profile());
  climate_->target_temperature=NAN; climate_->current_temperature=NAN;
  if(!configured()) {
    // A pre-0.6.0 firmware may have a different descriptor on the same fabric.
    // Keep existing pairing untouched until the user performs factory reset.
    uint32_t pin=0, reset_ok=0;
    bool legacy_identity=false;
    if(nvs_open("chip-factory",NVS_READONLY,&h)==ESP_OK) {
      legacy_identity=nvs_get_u32(h,"pin-code",&pin)==ESP_OK; nvs_close(h);
    }
    if(nvs_open("alefa-auto",NVS_READONLY,&h)==ESP_OK) {
      nvs_get_u32(h,"reset-ok",&reset_ok); nvs_close(h);
    }
    if(legacy_identity && reset_ok!=0x0601a1ef) {
      migration_required_=true; snapshot_("reset_required"); return;
    }
  }
  if(configured()) {
    if(brand_sensor_) brand_sensor_->publish_state(stored_.brand);
    if(model_sensor_) model_sensor_->publish_state(stored_.model);
  }
  rx_.reserve(256);
  spi_started_=mhi::start(profile()==Profile::MHI_AC);
  listening_=true; listen_since_=millis();
  if(!spi_started_) ESP_LOGE(TAG,"SPI2/RMT unavailable");
  if(!spi_started_ && profile()==Profile::MHI_AC) { snapshot_("spi_error"); return; }
  snapshot_("detecting");
}
bool ApplianceAuto::mhi_loop_() {
  mhi::Sample sample;
  const bool saved=profile()==Profile::MHI_AC;
  const bool received=spi_started_ && mhi::latest(sample);
  const uint32_t now=millis();
  const bool fresh=received && uint32_t(now-sample.at)<mhi::STALE_MS;
  if(saved || fresh || (spi_started_ && mhi::clock_recent(now) && !online_)) {
    if(!listening_) {
      resume_probe_=!saved;
      mhi::passive(); listening_=true; waiting_=false; commands_.clear();
      beeper_armed_=false; online_=false; control_ready_=false; generation_.fetch_add(1);
      phase_=Phase::REGISTER; next_ms_=now;
    }
    listen_since_=now;
    if(fresh) {
      if(configured() && !saved) {
        if(!mismatch_) { mismatch_=true; snapshot_("profile_mismatch"); }
        return true;
      }
      if(!online_) {
        if(int32_t(now-next_ms_)<0 && !saved) return true;
        detected_=StoredProfile{};
        detected_.type=Profile::MHI_AC;
        std::strcpy(detected_.brand,"Mitsubishi Heavy Industries");
        std::strcpy(detected_.model,"CNS SPI");
        wire_x50_=wire_cn105_=wire_s21_=false;
        state_=State{}; capabilities_=ServiceCapabilities{};
        sample.apply(state_); mhi_bytes_=sample.bytes;
        ESP_LOGI(TAG,"Verified MHI CNS SPI, %u bytes",unsigned(mhi_bytes_));
        accept_profile_();
      } else {
        last_status_ms_=sample.at;
        if(mhi_bytes_!=sample.bytes || uint32_t(now-last_poll_ms_)>=500) {
          last_poll_ms_=now; mhi_bytes_=sample.bytes;
          sample.apply(state_); publish_state_(state_); snapshot_("connected");
        }
      }
    } else if(online_ && uint32_t(now-last_status_ms_)>=mhi::STALE_MS) {
      online_=false; mhi_bytes_=0; phase_=Phase::REGISTER;
      pending_fan_=-1; pending_swing_=-1; pending_mode_=-1; target_dirty_=false;
      generation_.fetch_add(1); state_=State{};
      climate_->current_temperature=NAN; climate_->publish_state();
      snapshot_("detecting");
    }
    return true;
  }
  if(!listening_) return false;
  if(spi_started_ && uint32_t(now-listen_since_)<1200) return true;
  auto *bus=static_cast<uart::IDFUARTComponent *>(parent_);
  if(uart_set_pin(static_cast<uart_port_t>(bus->get_hw_serial_number()),20,19,-1,-1)!=ESP_OK) {
    snapshot_("uart_error"); mark_failed(); return true;
  }
  listening_=false;
  begin_probe_(resume_probe_ ? candidate_ : ac_uart::initial(profile(),stored_.inverted));
  resume_probe_=false;
  return false;
}
bool ApplianceAuto::save_profile_() {
  nvs_handle_t h; if(nvs_open("alefa-auto",NVS_READWRITE,&h)!=ESP_OK) return false;
  const bool ok=nvs_set_blob(h,"profile",&detected_,sizeof(detected_))==ESP_OK &&
      nvs_set_u32(h,"reset-ok",0)==ESP_OK && nvs_commit(h)==ESP_OK;
  nvs_close(h); return ok;
}
bool ApplianceAuto::clear_profile() {
  // Mark intentional re-identification before removing the profile. Never
  // erase the namespace, network settings, fabric data or board identity.
  nvs_handle_t h;
  if(nvs_open("alefa-auto",NVS_READWRITE,&h)!=ESP_OK)return false;
  bool ok=nvs_set_u32(h,"reset-ok",0x0601a1ef)==ESP_OK;
  if(ok) {
    const auto err=nvs_erase_key(h,"profile");
    ok=(err==ESP_OK || err==ESP_ERR_NVS_NOT_FOUND) && nvs_commit(h)==ESP_OK;
  }
  nvs_close(h);
  if(!ok)return false;
  mhi::silence();
  control_ready_.store(false);
  beeper_armed_=false;
  online_=false; commands_.clear(); generation_.fetch_add(1);
  return true;
}
void ApplianceAuto::reidentify() {
  if(rebooting_)return;
  if(!clear_profile()) {
    ESP_LOGE(TAG,"Cannot clear the appliance profile, skipping reboot");
    return;
  }
  rebooting_=true;
  ESP_LOGI(TAG,"Appliance profile cleared, restarting discovery");
  App.safe_reboot();
}
bool ApplianceAuto::set_wire_(bool s21,bool inverted) {
  auto *bus=static_cast<uart::IDFUARTComponent *>(parent_);
  bus->set_flush_timeout(100);
  bus->flush(); bus->flush_input();
  bus->set_baud_rate((s21 || wire_cn105_) ? 2400 : candidate_==ac_uart::GREE ? 4800 : 9600); bus->set_data_bits(8);
  bus->set_parity((s21 || wire_cn105_ || wire_x50_ || candidate_==ac_uart::GREE) ? uart::UART_CONFIG_PARITY_EVEN : uart::UART_CONFIG_PARITY_NONE);
  bus->set_stop_bits(s21 ? 2 : 1);
  if(bus->apply_settings_live()!=ESP_OK) return false;
  if(uart_set_line_inverse(static_cast<uart_port_t>(bus->get_hw_serial_number()),
      inverted ? UART_SIGNAL_TXD_INV|UART_SIGNAL_RXD_INV : 0)!=ESP_OK) return false;
  bus->flush_input(); rx_.clear(); wire_s21_=s21; return true;
}
void ApplianceAuto::begin_probe_(uint8_t candidate) {
  control_ready_.store(false);
  beeper_armed_=false;
  generation_.fetch_add(1);
  online_=false; commands_.clear(); waiting_=false;
  // Never try inverted Fujitsu on a saved non-Fujitsu bus.
  candidate_=candidate%((!configured()||profile()==Profile::FUJITSU_AC)?ac_uart::FUJITSU+1:ac_uart::FUJITSU);
  wire_cn105_=candidate_>=4 && candidate_<6; wire_x50_=candidate_>=6 && candidate_<8;
  pending_mode_=-1;target_dirty_=false;pending_fan_=-1;pending_swing_=-1;
  fu_=fujitsu::Session{};
  ac_bus_=ac_uart::Session{};
  capabilities_=ServiceCapabilities{};
  if(is_ac(profile()) && std::isfinite(state_.temperature)) {
    state_.temperature=NAN; climate_->current_temperature=NAN; climate_->publish_state();
    if(matter_->ready()) {
      const uint32_t generation=generation_.load();
      chip::DeviceLayer::SystemLayer().ScheduleLambda([this,generation](){
        if(generation!=generation_.load()) return;
        auto unknown=esp_matter_nullable_int16(nullable<int16_t>());
        esp_matter::attribute::update(1,0x0201,0x0000,&unknown);
      });
    }
  }
  state_=State{}; temperature_ms_=0;
  detected_=StoredProfile{}; detected_.inverted=candidate_&1;
  if(candidate_==ac_uart::FUJITSU) {
    phase_=Phase::REGISTER;
    // The C3 uses a standard UART with both signals inverted. GPIO20/19
    // remain attached to the same UART via uart_set_pin() in mhi_loop_().
    if(!set_wire_(false,true)){mhi::passive();snapshot_("uart_error");mark_failed();return;}
    detected_.inverted=1;
    next_ms_=millis();
    ESP_LOGI(TAG,"Fujitsu TFSXW1: inverted 9600 8N1, Init1/Init2/CAP/A/B");
    snapshot_(mismatch_ ? "profile_mismatch" : "fujitsu_init");
    return;
  }
  phase_=(candidate_<2 || wire_cn105_ || wire_x50_) ? Phase::REGISTER : Phase::STATUS1;
  if(ac_uart::selected(candidate_)) {
    detected_.inverted=0;
    // Only a pair of validated indoor replies may populate detected_.type.
  }
  else if(wire_x50_) { detected_.type=Profile::X50_AC; std::strcpy(detected_.brand,"Daikin (X50A)");}
  else if(wire_cn105_) { detected_.type=Profile::CN105_AC; std::strcpy(detected_.brand,"Mitsubishi Electric"); }
  else if(candidate_>=2) { detected_.type=Profile::S21_AC; std::strcpy(detected_.brand,"Daikin (S21)"); }
  if(!set_wire_(candidate_>=2 && candidate_<4,detected_.inverted)) { snapshot_("uart_error"); mark_failed(); return; }
  next_ms_=millis()+300; snapshot_(mismatch_ ? "profile_mismatch" : "detecting");
}
void ApplianceAuto::fujitsu_next_() {
  using fujitsu::Step;
  // Like the C3, drain pending controls before the next scheduled poll.
  // A reconnect may only resume unsent actions for this same recent unit.
  if(fu_.step==Step::A || fu_.step==Step::B) {
    if(fu_.resume && (mismatch_ || uint32_t(millis()-last_status_ms_)>=10000 ||
       fujitsu::feature_mask(capabilities_)!=stored_.fu_features)){
      fu_.resume=false;commands_.clear();
    }
    if((control_allowed_() || fu_.resume) && !commands_.empty()){
      auto write=fujitsu::take_one(commands_.front(),state_,fu_.written);
      if(commands_.front().empty())commands_.pop_front();
      if(!write.empty() && fujitsu::append_written(fu_.written,write)){
        fu_.step=Step::WRITE;
        send_(std::move(write),Purpose::WRITE);return;
      }
    }
    if(!fu_.written.empty())fu_.step=Step::VERIFY;
    else fu_.resume=false;
  }
  auto frame=fu_.step==Step::VERIFY?fujitsu::verify_query(fu_.written):fujitsu::query(fu_.step);
  if(frame.empty()){begin_probe_(ac_uart::FUJITSU);return;}
  send_(std::move(frame),phase_==Phase::READY?Purpose::POLL:Purpose::PROBE);
}

void ApplianceAuto::fujitsu_complete_(bool ok,const std::vector<uint8_t>&frame) {
  using fujitsu::Step;
  const uint32_t now=millis();
  next_ms_=fujitsu::next_request_ms(sent_ms_,now);
  const bool handshake=fu_.step==Step::INIT1 || fu_.step==Step::INIT2 || fu_.step==Step::CAP;
  const bool rejected=ok && frame.size()>=8 && frame[5]!=1;
  if(!ok || rejected) {
    if(handshake || ++fu_.missed>=fujitsu::MAX_MISSED) {
      // New installations still need a bounded search across other brands.
      if(!configured() && ++fu_.init_attempts>=3){begin_probe_(0);return;}
      const bool resume=(fu_.resume || (phase_==Phase::READY && online_)) &&
          !mismatch_ && !commands_.empty() && uint32_t(now-last_status_ms_)<10000;
      const uint8_t attempts=fu_.init_attempts;
      if(!resume)commands_.clear();
      if(online_) {
        ESP_LOGW(TAG,"Fujitsu: five unanswered requests, restarting Init1");
        generation_.fetch_add(1);
        climate_->current_temperature=NAN;climate_->publish_state();
      }
      online_=false;control_ready_.store(false);phase_=Phase::REGISTER;
      fu_=fujitsu::Session{};fu_.init_attempts=attempts;fu_.resume=resume;
      capabilities_=ServiceCapabilities{};
      next_ms_=now;snapshot_(mismatch_?"profile_mismatch":"fujitsu_init");return;
    }
    if(fu_.step==Step::WRITE){
      // ACK loss is not evidence that the write failed. Read it back.
      ESP_LOGW(TAG,"Fujitsu: missing or negative write ACK, verifying");
      fu_.step=fu_.poll;
    } else if(fu_.step==Step::VERIFY) {
      fu_.written.clear();fu_.resume=false;
      fu_.recovering=true;control_ready_.store(false);
      fu_.step=fu_.poll=Step::A;
    }
    // A lost status response keeps the same group for the next request.
    return;
  }
  switch(fu_.step) {
    case Step::INIT1:fu_.step=Step::INIT2;return;
    case Step::INIT2:
      fu_.step=Step::CAP;snapshot_(mismatch_?"profile_mismatch":"fujitsu_cap");return;
    case Step::CAP:
      fujitsu::features(Step::CAP,frame,capabilities_);
      fu_.step=fu_.poll=Step::A;
      ESP_LOGI(TAG,"Fujitsu: CAP received, starting A/B polling");
      break;
    case Step::A: {
      State sample=state_;
      if(!fujitsu::status(frame,capabilities_,sample)){
        fujitsu_complete_(false,{});return;
      }
      fu_.recovering=false;
      fu_.step=fu_.poll=Step::B;
      if(phase_!=Phase::READY) {
        state_=sample;
        if(++fu_.samples>=2){
          detected_.type=Profile::FUJITSU_AC;detected_.inverted=1;
          std::strcpy(detected_.brand,"Fujitsu");
          std::strcpy(detected_.model,"UTY-TFSXW1 compatible");
          detected_.fu_features=fujitsu::feature_mask(capabilities_);
          accept_profile_();
        }
      } else {
        online_=true;last_status_ms_=last_poll_ms_=now;publish_state_(sample);snapshot_("connected");
      }
      break;
    }
    case Step::B: {
      State sample=state_;
      fujitsu::auxiliary(frame,capabilities_,sample);
      fu_.step=fu_.poll=Step::A;
      if(phase_==Phase::READY){
        publish_state_(sample);snapshot_("connected");
      }else state_=sample;
      break;
    }
    case Step::WRITE:
      fu_.step=fu_.poll;
      break;
    case Step::VERIFY: {
      State sample=state_;
      if(!fujitsu::confirmed(fu_.written,frame))
        ESP_LOGW(TAG,"Fujitsu readback differs from request, using returned values");
      if(!fujitsu::apply_readback(frame,capabilities_,sample)){
        fujitsu_complete_(false,{});return;
      }
      fu_.written.clear();fu_.resume=false;
      fu_.step=fu_.poll;
      if(phase_==Phase::READY){
        publish_state_(sample);snapshot_("connected");
      }else state_=sample;
      break;
    }
  }
  fu_.missed=0;
}

bool ApplianceAuto::fujitsu_control_(int power,int mode,float target,int fan) {
  Mode previous=fujitsu::planned_mode(fu_.written,state_.fu_mode);
  if(!commands_.empty())previous=fujitsu::planned_mode(commands_.back(),previous);
  auto frame=fujitsu::control(state_,previous,power,mode,target,fan);
  if(frame.empty())return false;
  if(power==0 || mode==0)commands_.clear();
  enqueue_(std::move(frame));return true;
}
void ApplianceAuto::ac_uart_next_() {
  using ac_uart::Step;
  const bool probing=phase_!=Phase::READY;
  if(!probing) {
    if(ac_bus_.step==Step::CLEAR) {
      // Clear Gree's update marker exactly once, with the same settings.
      auto clear=gree::clear(request_);
      if(clear.empty()) { begin_probe_(candidate_);return; }
      ac_bus_.g.rx.clear();
      send_(std::move(clear),Purpose::WRITE);return;
    }
    if(ac_bus_.step==Step::IDLE) {
      if(ac_bus_.pending.any()) {
        auto write=ac_bus_.write(candidate_,state_);
        if(!write.empty()) {
          ac_bus_.step=Step::APPLY;
          send_(std::move(write),Purpose::WRITE);return;
        }
        ESP_LOGW(TAG,"Discarded invalid AC setting; refreshing indoor state");
      } else if(uint32_t(millis()-last_poll_ms_)<(candidate_==ac_uart::GREE ? 900U : 3000U)) {
        return;
      }
    }
  }
  send_(ac_bus_.query(candidate_),probing?Purpose::PROBE:Purpose::POLL);
}
void ApplianceAuto::ac_uart_complete_(bool ok,const State &sample) {
  using ac_uart::Step;
  waiting_=false;
  const bool gree_bus=candidate_==ac_uart::GREE;
  const uint32_t now=millis();
  // Allow UART turn-around even with late replies. Gree needs >=300 ms
  // between frame starts, including the two parts of a setting change.
  const uint32_t gap=gree_bus?350U:300U;
  next_ms_=uint32_t(now-sent_ms_)+75<gap ? sent_ms_+gap : now+75;
  if(purpose_==Purpose::PROBE) {
    if(!ok) {
      if(phase_==Phase::STATUS1 && !ac_bus_.retried) {
        ac_bus_.retried=true;
        if(gree_bus)ac_bus_.g.short_poll=true; // Midea alternates query versions.
        return;
      }
      begin_probe_(candidate_+1);return;
    }
    if(phase_==Phase::STATUS1) { phase_=Phase::STATUS2;return; }
    if(phase_!=Phase::STATUS2) { begin_probe_(candidate_);return; }
    detected_.type=gree_bus ? Profile::GREE_AC : Profile::MIDEA_AC;
    std::strcpy(detected_.brand,gree_bus?"Gree":"Midea");
    std::strcpy(detected_.model,gree_bus?"Gree UART":"Midea AC UART");
    state_=sample;
    ESP_LOGI(TAG,"Verified %s, %s",detected_.model,
        gree_bus?(ac_bus_.g.short_poll?"4800 8E1 LEN 2C":"4800 8E1 LEN 2F"):"9600 8N1");
    accept_profile_();return;
  }
  if(purpose_==Purpose::WRITE) {
    // Some units acknowledge only queries. Never repeat a write or assume
    // a write reply proves the setting changed. Always poll before the next.
    if(!ok)ESP_LOGW(TAG,"No AC write reply; requesting actual state");
    ac_bus_.step=gree_bus && ac_bus_.step==Step::APPLY ? Step::CLEAR : Step::VERIFY;
    return;
  }
  if(!ok) { begin_probe_(candidate_);return; }
  ac_bus_.step=Step::IDLE;
  last_status_ms_=last_poll_ms_=now;
  publish_state_(sample);snapshot_("connected");
}
void ApplianceAuto::probe_next_() {
  if(ac_uart::selected(candidate_)){ac_uart_next_();return;}
  if(candidate_==ac_uart::FUJITSU){fujitsu_next_();return;}
  if(wire_x50_) {
    const uint8_t cmd=phase_==Phase::REGISTER?0xaa:phase_==Phase::MODEL?0xba:phase_==Phase::SERVICES?0xbb:0xca;
    send_(x50_query(cmd),Purpose::PROBE);return;
  }
  if(wire_cn105_) {
    send_(phase_==Phase::REGISTER ? cn_connect() : cn_query(2),Purpose::PROBE); return;
  }
  switch(phase_) {
  case Phase::REGISTER: send_(tai_request(0,0),Purpose::PROBE); break;
  case Phase::ID1: case Phase::ID2: case Phase::VERIFY_ID: send_(tai_request(0,4),Purpose::PROBE); break;
  case Phase::BRAND: send_(tai_request(0,5),Purpose::PROBE); break;
  case Phase::MODEL: send_(wire_s21_ ? s21_request('F','C') : tai_request(0,6),Purpose::PROBE); break;
  case Phase::SERVICES: send_(tai_request(0,7),Purpose::PROBE); break;
  case Phase::STATUS1: case Phase::STATUS2:
    send_(wire_s21_ ? s21_request('F','1') : tai_request(0,8),Purpose::PROBE); break;
  default: break;
  }
}
void ApplianceAuto::send_(std::vector<uint8_t> frame,Purpose purpose) {
  static_cast<uart::IDFUARTComponent *>(parent_)->flush_input();
  request_=std::move(frame); rx_.clear(); s21_ack_=false; purpose_=purpose;
  write_array(request_);waiting_=true;sent_ms_=millis();
}
void ApplianceAuto::receive_() {
  const bool ac=ac_uart::selected(candidate_);
  const bool fu=candidate_==ac_uart::FUJITSU;
  const uint32_t limit=ac ? ac_uart::TIMEOUT_MS : wire_cn105_ ? 2000U : 700U;
  // C3 drains queued bytes first, then checks for a missing response.
  // Other protocols retain their original strict receive deadline.
  auto expired=[&](){
    return waiting_ && !fu && uint32_t(millis()-sent_ms_)>limit;
  };
  uint8_t b; size_t budget=256;
  while(budget-- && available() && !expired() && read_byte(&b)) {
    if(expired())break;
    if(ac) {
      State sample;
      if(waiting_ && ac_bus_.feed(candidate_,b,millis(),sample)) {
        ac_uart_complete_(true,sample);return;
      }
      continue;
    }
    if(candidate_==ac_uart::FUJITSU) {
      if(waiting_ && fujitsu::feed(fu_,rx_,request_,b,millis())) {
        auto frame=rx_;complete_(true,frame);return;
      }
      continue;
    }
    if(wire_x50_ || wire_cn105_) {
      if(!waiting_)continue;
      // Search complete suffixes. A truncated frame or stray sync byte must
      // not swallow the following valid answer to this particular command.
      const uint8_t sync=wire_x50_?6:0xfc;
      const uint8_t cmd=wire_x50_?request_[1]:request_[1]==0x5a?0x7a:request_[1]==0x41?0x61:0x62;
      if(rx_.empty() && b!=sync)continue;
      if(rx_.size()>=(wire_x50_?64U:22U))rx_.erase(rx_.begin());
      rx_.push_back(b);
      for(size_t i=0;i+6<=rx_.size();++i) {
        if(rx_[i]!=sync || rx_[i+1]!=cmd)continue;
        const size_t length=wire_x50_?rx_[i+2]:size_t(rx_[i+4])+6;
        if(length!=rx_.size()-i)continue;
        std::vector<uint8_t> frame(rx_.begin()+i,rx_.end());
        if(wire_x50_ ? !x50_valid(frame,cmd) : !cn_valid(frame,cmd))continue;
        if(wire_cn105_ && cmd==0x62 && (frame[4]!=16 || frame[5]!=request_[5]))continue;
        complete_(true,frame);return;
      }
    } else if(wire_s21_) {
      if(!waiting_)continue;
      // S21 requires a standalone ACK followed by the expected message.
      // Never search arbitrary payloads for 0x06 (also the TaiSEIA length
      // byte). A single local echo before or after the ACK is harmless.
      if(rx_.empty() && b!=2) {
        if(b!=6 || s21_ack_) {complete_(false);return;}
        s21_ack_=true;
        if(purpose_==Purpose::WRITE){complete_(true);return;}
        continue;
      }
      rx_.push_back(b);
      if(rx_==request_) {rx_.clear();continue;}
      if(rx_.size()<9)continue;
      if(s21_ack_ && s21_valid(rx_,request_[1]+1,request_[2],4)) {
        auto frame=rx_;
        set_timeout("s21_ack",45,[this,slot=candidate_](){
          if(!listening_ && wire_s21_ && slot==candidate_)write_byte(6);
        });
        complete_(true,frame);return;
      }
      complete_(false);return;
    } else {
      const bool live=phase_==Phase::READY && online();
      if(!waiting_ && !live)continue;
      const bool services=waiting_ && purpose_==Purpose::PROBE && phase_==Phase::SERVICES;
      if(rx_.size()>=200)rx_.erase(rx_.begin());
      rx_.push_back(b);
      for(size_t i=0;i+5<=rx_.size();++i) {
        const size_t n=rx_.size()-i;
        if(rx_[i]!=n)continue;
        const bool status=rx_[i+1]==0 && rx_[i+2]==8 && n>=7 && (n-4)%3==0;
        const bool reply=waiting_ && n>=6 && rx_[i+1]==request_[1] && rx_[i+2]==request_[2];
        if(!services && !reply && !(live && status))continue;
        if(xor_sum(rx_.data()+i,n)!=0)continue;
        std::vector<uint8_t> frame(rx_.begin()+i,rx_.end());
        if(purpose_!=Purpose::WRITE && frame==request_)continue;
        if(services) {
          ServiceCapabilities candidate;
          if(!tai_capabilities(frame,candidate))continue;
        } else if(reply) {
          if(frame[1]==0 && ((frame[2]==4 && n!=6) || (frame[2]==8 && !status)))continue;
        } else {
          State updated;bool conflict=false;
          if(tai_update(frame,profile(),state_,updated,&conflict)) {
            last_status_ms_=millis(); publish_state_(updated); snapshot_("connected");
          } else if(conflict) {
            begin_probe_(candidate_);return;
          }
          rx_.clear();break;
        }
        complete_(true,frame);return;
      }
    }
  }
  if(expired() || (fu && waiting_ && uint32_t(millis()-sent_ms_)>=fujitsu::RESPONSE_MS)) {
    if(ac)ac_uart_complete_(false,State{});
    else complete_(false);
  }
}
void ApplianceAuto::complete_(bool ok,const std::vector<uint8_t>&frame) {
  waiting_=false; rx_.clear(); next_ms_=millis()+100;
  if(candidate_==ac_uart::FUJITSU){fujitsu_complete_(ok,frame);return;}
  if(purpose_==Purpose::WRITE) {
    if(!ok) {
      ESP_LOGW(TAG,"Control acknowledgement missing; discarding remaining commands");
      commands_.clear(); online_=false; snapshot_("no_response");
    }
    last_poll_ms_=0; return;
  }
  if(purpose_==Purpose::TEMPERATURE) {
    if(wire_x50_) {
      State updated=state_;
      if(ok && (request_[1]==0xbd?x50_temperatures(frame,updated):x50_swing(frame,updated))) {
        if(request_[1]==0xbd)temperature_ms_=millis();
        publish_state_(updated);snapshot_("connected");
      }
      if(request_[1]==0xbd)x50_telemetry_(0xbe);
      return;
    }
    if(wire_cn105_) {
      float t;
      if(ok && cn_temperature(frame,t)) {state_.temperature=t;temperature_ms_=millis();publish_state_(state_);snapshot_("connected");}
      return;
    }
    if(ok && s21_valid(frame,'S','H',4) && frame[3]>='0' && frame[3]<='9' &&
       frame[4]>='0' && frame[4]<='9' && frame[5]>='0' && frame[5]<='9' && (frame[6]=='+' || frame[6]=='-')) {
      float t=((frame[3]-'0')+(frame[4]-'0')*10+(frame[5]-'0')*100)/10.0f;
      if(frame[6]=='-') t=-t;
      if(t>=-40 && t<=85) { state_.temperature=t; temperature_ms_=millis(); }
    }
    return;
  }
  State s;
  if(purpose_==Purpose::POLL) {
    if(ok && (wire_x50_ ? x50_state(frame,state_,s) : wire_cn105_ ? cn_state(frame,s) : wire_s21_ ? s21_state(frame,s) : tai_update(frame,profile(),state_,s))) {
      if(wire_cn105_) {s.cn_temp_b=s.cn_temp_b || state_.cn_temp_b; if(!std::isfinite(s.target)) s.target=state_.target;}
      if((wire_s21_ || wire_cn105_) && uint32_t(millis()-temperature_ms_)<20000) s.temperature=state_.temperature;
      if(wire_x50_ && uint32_t(millis()-temperature_ms_)>=20000)s.temperature=NAN;
      online_=true; last_status_ms_=millis(); publish_state_(s); snapshot_("connected");
      if(wire_x50_)x50_telemetry_(0xbd);
      if(wire_s21_ || wire_cn105_) set_timeout("temperature",150,[this,slot=candidate_](){
        if(!listening_ && slot==candidate_ && online() && !waiting_ && commands_.empty() && phase_==Phase::READY) send_(wire_cn105_ ? cn_query(3) : s21_request('R','H'),Purpose::TEMPERATURE);
      });
    } else {
      // Re-handshake before accepting any more controls, including after hot swapping.
      begin_probe_((wire_x50_?6:wire_cn105_?4:wire_s21_?2:0)+stored_.inverted);
    }
    return;
  }
  if(wire_x50_) {
    if(phase_==Phase::REGISTER) {
      if(!ok||!x50_ready(frame)){begin_probe_(candidate_+1);return;}
      phase_=Phase::MODEL;
    } else if(phase_==Phase::MODEL) {
      if(ok && frame.size()>=26) {
        size_t n=0;for(size_t i=5;i+1<frame.size()&&n<39;i++) {
          if(frame[i]==0)break;
          if(frame[i]<32||frame[i]>126){n=0;break;}
          detected_.model[n++]=char(frame[i]);
        }
        detected_.model[n]=0;
      }
      phase_=Phase::SERVICES;
    } else if(phase_==Phase::SERVICES)phase_=Phase::STATUS1;
    else {
      if(!ok||!x50_state(frame,State{},s)){begin_probe_(candidate_+1);return;}
      state_=s;
      if(phase_==Phase::STATUS1)phase_=Phase::STATUS2;
      else {accept_profile_();return;}
    }
    return;
  }
  if(wire_cn105_) {
    if(phase_==Phase::REGISTER) {
      if(!ok || !cn_valid(frame,0x7a)) {begin_probe_(candidate_+1);return;}
      phase_=Phase::STATUS1;
    } else {
      if(!ok || !cn_state(frame,s)) {begin_probe_(candidate_+1);return;}
      if (phase_==Phase::STATUS2) {
        s.cn_temp_b=s.cn_temp_b || state_.cn_temp_b;
        if (!std::isfinite(s.target)) s.target=state_.target;
      }
      state_=s;
      if(phase_==Phase::STATUS1) phase_=Phase::STATUS2;
      else {accept_profile_();return;}
    }
    return;
  }
  switch(phase_) {
  case Phase::REGISTER:
    // TaiXia registration optionally carries a big-endian SA ID at 6..7.
    // Only use a supplied ID as a consistency check, never as identification.
    if(ok && frame.size()>=11 && frame[6]==0 && frame[7]!=0 && frame[7]!=0xff) {
      if(frame[7]!=1 && frame[7]!=4) {begin_probe_(candidate_+1);return;}
      detected_.type=frame[7]==1 ? Profile::TAI_AC : Profile::TAI_DEHUM;
    }
    phase_=Phase::ID1; break;
  case Phase::ID1:
    if(ok && detected_.type!=Profile::UNKNOWN && tai_identity(frame)!=detected_.type) {
      begin_probe_(candidate_+1);return;
    }
    detected_.type=ok ? tai_identity(frame) : Profile::UNKNOWN;
    if(detected_.type==Profile::UNKNOWN) { begin_probe_(candidate_+1); return; }
    phase_=Phase::ID2; break;
  case Phase::ID2:
    if(!ok || tai_identity(frame)!=detected_.type) { begin_probe_(candidate_+1); return; }
    phase_=Phase::BRAND; break;
  case Phase::VERIFY_ID:
    // Class must agree both before and after the two complete status reads.
    if(!ok || tai_identity(frame)!=detected_.type) { begin_probe_(candidate_+1);return; }
    accept_profile_();return;
  case Phase::BRAND: {
    auto brand=ok ? tai_text(frame,5) : std::string();
    std::strncpy(detected_.brand,brand.c_str(),39); phase_=Phase::MODEL; break;
  }
  case Phase::MODEL:
    if(wire_s21_) {
      if(ok) std::snprintf(detected_.model,sizeof(detected_.model),"S21 code %02X%02X%02X%02X",frame[3],frame[4],frame[5],frame[6]);
      accept_profile_(); return;
    } else {
      const auto model=ok ? tai_text(frame,6) : std::string();
      std::strncpy(detected_.model,model.c_str(),39); phase_=Phase::SERVICES;
    }
    break;
  case Phase::SERVICES:
    if(ok) tai_capabilities(frame, capabilities_);
    phase_=Phase::STATUS1;
    break;
  case Phase::STATUS1: case Phase::STATUS2:
    if(!ok || !(wire_s21_ ? s21_state(frame,s) : tai_state(frame,detected_.type,s))) {
      begin_probe_(candidate_+1); return;
    }
    if (phase_ == Phase::STATUS2 && !wire_s21_) {
      // Each initial reply must independently contain the required core.
      // Preserve optional fields that only the first reply included.
      State combined;
      if (tai_update(frame, detected_.type, state_, combined)) s=combined;
    }
    state_=s;
    if(phase_==Phase::STATUS1) phase_=Phase::STATUS2;
    else if(wire_s21_) phase_=Phase::MODEL;
    else phase_=Phase::VERIFY_ID;
    break;
  default: break;
  }
}
void ApplianceAuto::accept_profile_() {
  if(!configured()) {
    if(!save_profile_()) { snapshot_("storage_error"); next_ms_=millis()+5000; return; }
    snapshot_("identified_restarting"); rebooting_=true;
    ESP_LOGI(TAG,"Verified profile %u; rebooting once to build HA/Matter entities",unsigned(detected_.type));
    set_timeout("profile_restart",1200,[](){ App.safe_reboot(); }); return;
  }
  const bool brand_changed=stored_.brand[0] && detected_.brand[0] && std::strcmp(stored_.brand,detected_.brand)!=0;
  const bool model_changed=stored_.model[0] && detected_.model[0] && std::strcmp(stored_.model,detected_.model)!=0;
  const bool features_changed=profile()==Profile::FUJITSU_AC && stored_.fu_features!=detected_.fu_features;
  const bool migrate_fu=profile()==Profile::FUJITSU_AC && detected_.type==profile() &&
      !stored_.inverted && detected_.inverted==1 && !brand_changed && !model_changed && !features_changed;
  if(migrate_fu) {
    if(!save_profile_()){
      begin_probe_(ac_uart::FUJITSU);snapshot_("storage_error");return;
    }
    stored_.inverted=1;
  }
  if(profile()!=detected_.type || stored_.inverted!=detected_.inverted || brand_changed || model_changed || features_changed) {
    mismatch_=true; online_=false; snapshot_("profile_mismatch");
    // Preserve the commissioned descriptor until explicit re-identification.
    next_ms_=millis()+5000; phase_=Phase::ID1;
    begin_probe_(candidate_); next_ms_=millis()+5000; return;
  }
  mismatch_=false; phase_=Phase::READY; online_=true;
  last_status_ms_=millis(); last_poll_ms_=millis();
  // This is the final, matching appliance handshake, not a status poll or
  // the provisional identification that still needs its first reboot.
  const uint8_t beep=beeper_service(profile());
  beeper_armed_=beep!=0xff&&(!capabilities_.known||
      (capabilities_.present[beep]&&capabilities_.writable[beep]));
  beeper_due_ms_=millis()+3000;
  publish_state_(state_); snapshot_("connected");
  if(brand_sensor_) brand_sensor_->publish_state(detected_.brand[0] ? detected_.brand : "Unknown (TaiSEIA)");
  if(model_sensor_) model_sensor_->publish_state(detected_.model[0] ? detected_.model : "Not reported");
}
void ApplianceAuto::poll_() {
  last_poll_ms_=millis();
  send_(wire_x50_ ? x50_query(0xca) : wire_cn105_ ? cn_query(2) : wire_s21_ ? s21_request('F','1') : tai_request(0,8),Purpose::POLL);
}
bool ApplianceAuto::send_handshake_beeper_() {
  if(!beeper_armed_||int32_t(millis()-beeper_due_ms_)<0||
     !control_allowed_()||!beeper_writable(profile(),state_,capabilities_))return false;
  // Consume before touching UART. No retry, timer re-arm or queue coalescing
  // can send a second automatic ON within this handshake.
  beeper_armed_=false;
  generation_.fetch_add(1);
  const uint8_t service=beeper_service(profile());
  send_(tai_request(profile()==Profile::TAI_DEHUM?4:1,uint8_t(0x80|service),
                    service_switch_raw(profile(),service,true)),Purpose::WRITE);
  return true;
}
bool ApplianceAuto::control_allowed_() const {
  return configured() && online_ && !mismatch_ && phase_==Phase::READY &&
         !(profile()==Profile::FUJITSU_AC && fu_.recovering) &&
         uint32_t(millis()-last_status_ms_)<(profile()==Profile::MHI_AC ? mhi::STALE_MS : 15000);
}
void ApplianceAuto::enqueue_(std::vector<uint8_t> frame) {
  if(frame.empty()) return;
  if(profile()==Profile::FUJITSU_AC) {
    if(commands_.empty())commands_.push_back(std::move(frame));
    else {
      auto merged=fujitsu::merge(commands_.back(),frame);
      if(!merged.empty())commands_.back()=std::move(merged);
    }
    return;
  }
  if(wire_x50_) {
    if(frame[1]==0xca&&(frame[6]&0x10))
      for(auto &cmd:commands_)if(cmd[1]==0xcb)x50_merge(cmd,x50_fan_swing(frame[6]&7,-1,-1,0));
    for(auto &cmd:commands_)if(cmd[1]==frame[1]){x50_merge(cmd,frame);return;}
    if(commands_.size()<8) {
      if(frame[1]==0xca) {
        auto it=std::find_if(commands_.begin(),commands_.end(),[](const auto &f){return f[1]==0xcb;});
        commands_.insert(it,std::move(frame));
      } else commands_.push_back(std::move(frame));
    }
    return;
  }
  if(wire_cn105_) {
    if(!commands_.empty()) cn_merge(commands_.back(),frame);
    else commands_.push_back(std::move(frame));
    return;
  }
  // Coalesce the same setting without dropping other fields in a pending call.
  for(auto &queued:commands_) {
    if(queued[1]==frame[1] && queued[2]==frame[2]) { queued=std::move(frame); return; }
  }
  if(commands_.size()<8) commands_.push_back(std::move(frame));
}
void ApplianceAuto::request_fan(int speed) {
  if(!is_ac(profile()) && profile()!=Profile::TAI_DEHUM) return;
  if(!control_allowed_() || speed<0 || speed>(is_ac(profile()) ? 3 : 4)) return;
  if (is_ac(profile()) && speed == 0) { request_climate(0, NAN); return; }
  generation_.fetch_add(1);
  if (speed == 0) commands_.clear();
  if (profile()==Profile::TAI_DEHUM) {
    if(speed==0) enqueue_(tai_request(4,0x80,0));
    else { enqueue_(tai_request(4,0x8e,speed)); enqueue_(tai_request(4,0x80,1)); }
  } else if(profile()==Profile::FUJITSU_AC) {
    fujitsu_control_(1,-1,NAN,speed);
  } else if(is_gree_midea(profile())) {
    ac_bus_.pending.merge({1,-1,NAN,speed});
  } else if(profile()==Profile::MHI_AC) {
    mhi::submit({1,-1,NAN,speed});
  } else if (profile()==Profile::X50_AC) {
    request_climate(-1,NAN,speed);request_power(true);
  } else if (profile()==Profile::CN105_AC) {
    enqueue_(cn_control(1,-1,NAN,speed,-1,-1,state_));
  } else if (profile()==Profile::TAI_AC) {
    // Matter AC fan endpoint uses the same TaiSEIA fan-speed service as the
    // climate fan mode, while the thermostat entity continues to expose the
    // coarse Auto/Low/Medium/High modes.
    const uint8_t map[]{0,2,3,4};
    enqueue_(tai_request(1,0x82,map[std::min(speed,3)]));
    enqueue_(tai_request(1,0x80, speed == 0 ? 0 : 1));
  } else {
    auto p=state_.s21_raw;
    const std::vector<uint8_t> *pending=nullptr;
    if(waiting_ && purpose_==Purpose::WRITE) pending=&request_;
    if(!commands_.empty()) pending=&commands_.back();
    if(pending && pending->size()==9 && (*pending)[1]=='D' && (*pending)[2]=='1')
      std::copy_n(pending->begin()+3,4,p.begin());
    p[3] = speed==0 ? 'A' : speed==1 ? '3' : speed==2 ? '5' : '7';
    p[0] = speed==0 ? '0' : '1';
    enqueue_(s21_request('D','1',std::vector<uint8_t>(p.begin(),p.end())));
  }
}
void ApplianceAuto::matter_fan_mode(uint64_t value) {
  // Matter FanModeEnum: Off=0, Low=1, Medium=2, High=3, On=4,
  // Auto=5, Smart=6.  BC7215 normalizes On to High and Auto/Smart to
  // the appliance's automatic fan setting.
  if (!is_ac(profile()) || !control_allowed_() || value > 6) return;
  if (value == 0) {
    request_fan(0);
  } else if (value <= 3) {
    request_fan(static_cast<int>(value));
  } else if (value == 4) {
    request_fan(3);  // Matter On means the highest available fixed speed.
  } else {
    // Auto is a fan setting, not FanMode Off. Use the selected protocol and
    // preserve power/mode/target, just like the native climate fan control.
    request_climate(-1, NAN, 0);
  }
}
void ApplianceAuto::matter_fan_percent(uint64_t value) {
  if (!is_ac(profile()) || !control_allowed_() || value > 100) return;
  if (value == 0) request_fan(0);
  else if (value <= 33) request_fan(1);
  else if (value <= 66) request_fan(2);
  else request_fan(3);
}
void ApplianceAuto::matter_fan_speed(uint64_t value) {
  // MultiSpeed SpeedSetting is 0..3 for this endpoint. Zero is off when a
  // controller writes this attribute directly; Auto is represented by a
  // nullable SpeedSetting and is handled by matter_fan_mode/delegate below.
  if (!is_ac(profile()) || !control_allowed_() || value > 3) return;
  request_fan(static_cast<int>(value));
}
void ApplianceAuto::matter_vertical_swing(uint64_t value) {
  // Matter RockBitmap bit 1 (0x02) is the vertical/up-down vane.
  if (!is_ac(profile()) || (value != 0 && value != 2)) return;
  request_vertical_swing(value == 2);
}
void ApplianceAuto::request_service(uint8_t service, uint16_t value) {
  if(is_gree_midea(profile())) {
    if((service==14 || service==16) && value<=1)request_swing(service==16,value!=0);
    return;
  }
  if(profile()==Profile::FUJITSU_AC) {
    if(!control_allowed_())return;
    auto f=fujitsu::feature_command(state_,capabilities_,service,value);
    if(!f.empty()){generation_.fetch_add(1);enqueue_(std::move(f));}
    return;
  }
  if (profile()!=Profile::TAI_AC && profile()!=Profile::TAI_DEHUM) return;
  if (!control_allowed_() || service >= 0x80 || value > 0xFFFE) return;
  if(service==beeper_service(profile())&&
     (!beeper_writable(profile(),state_,capabilities_)||value>1))return;
  // Raw DH speed is Auto (0) or one of four fixed levels. Unlike Fan
  // percentage zero, an explicit service write must never turn power off.
  if (profile()==Profile::TAI_DEHUM && service==14 && value > 4) return;
  if (capabilities_.known && (!capabilities_.present[service] || !capabilities_.writable[service])) return;
  generation_.fetch_add(1);
  enqueue_(tai_request(profile()==Profile::TAI_DEHUM ? 4 : 1,
                       static_cast<uint8_t>(0x80 | service), value));
}
void ApplianceAuto::request_power(bool on) {
  if (!control_allowed_()) return;
  if (!on) {
    pending_mode_=-1; target_dirty_=false;
    pending_fan_.store(-1); pending_swing_.store(-1);
  }
  if(is_gree_midea(profile())) {
    generation_.fetch_add(1); ac_bus_.pending.merge({int(on)}); return;
  }
  if (profile() == Profile::TAI_AC || profile() == Profile::TAI_DEHUM) {
    if (!on) commands_.clear();
    request_service(0, on ? 1 : 0);
    return;
  }
  if(profile()==Profile::FUJITSU_AC) {
    generation_.fetch_add(1);
    if(!on)commands_.clear();
    fujitsu_control_(int(on),-1,NAN,-1);return;
  }
  if(profile()==Profile::MHI_AC) {
    generation_.fetch_add(1); mhi::submit({int(on)}); return;
  }
  if(profile()==Profile::X50_AC) {
    generation_.fetch_add(1);if(!on)commands_.clear();
    enqueue_(x50_control(on?1:0,-1,NAN));return;
  }
  if(profile()==Profile::CN105_AC) {
    generation_.fetch_add(1); if(!on) commands_.clear();
    enqueue_(cn_control(on?1:0,-1,NAN,-1,-1,-1,state_)); return;
  }
  if (profile() != Profile::S21_AC) return;
  auto p=state_.s21_raw;
  const std::vector<uint8_t> *pending=nullptr;
  if(waiting_ && purpose_==Purpose::WRITE) pending=&request_;
  if(!commands_.empty()) pending=&commands_.back();
  if(pending && pending->size()==9 && (*pending)[1]=='D' && (*pending)[2]=='1')
    std::copy_n(pending->begin()+3,4,p.begin());
  p[0]=on ? '1' : '0';
  generation_.fetch_add(1);
  if(!on) commands_.clear();
  enqueue_(s21_request('D','1',std::vector<uint8_t>(p.begin(),p.end())));
}
void ApplianceAuto::request_swing(bool horizontal, bool enabled) {
  if(is_gree_midea(profile())) {
    if(!control_allowed_() || !state_.value_valid[horizontal?16:14])return;
    generation_.fetch_add(1);
    ac_bus_.pending.merge({-1,-1,NAN,-1,horizontal?-1:int(enabled),horizontal?int(enabled):-1});
    return;
  }
  if(profile()==Profile::FUJITSU_AC) {
    request_service(horizontal?16:14,uint16_t(enabled));return;
  }
  if(profile()==Profile::MHI_AC && control_allowed_()) {
    if(horizontal && !long_mhi()) return;
    generation_.fetch_add(1);
    mhi::submit({-1,-1,NAN,-1,horizontal?-1:int(enabled),horizontal?int(enabled):-1});
    return;
  }
  if(profile()==Profile::X50_AC && control_allowed_()) {
    if(horizontal||!state_.value_valid[14])return;
    generation_.fetch_add(1);
    enqueue_(x50_fan_swing(x50_control_mode_(),-1,enabled?1:0,state_.x50_vane));return;
  }
  if(profile()==Profile::CN105_AC && control_allowed_()) {
    if(!state_.value_valid[horizontal?16:14]) return;
    generation_.fetch_add(1);
    enqueue_(cn_control(-1,-1,NAN,-1,horizontal?-1:int(enabled),horizontal?int(enabled):-1,state_)); return;
  }
  if (profile() != Profile::TAI_AC || !control_allowed_()) return;
  const uint8_t flag = horizontal ? 16 : 14, level = flag + 1;
  const bool flag_available = service_writable(state_, capabilities_, flag);
  const bool level_available = service_writable(state_, capabilities_, level);
  // If a position service is available, use 0 for moving and restore the
  // last stationary position when stopping; horizontal defaults to centre 3.
  if (flag_available || (!capabilities_.known && !level_available))
    request_service(flag, enabled ? 1 : 0);
  if (level_available)
    request_service(level, enabled ? 0 : (horizontal ? last_horizontal_level_ : last_vertical_level_));
}
bool ApplianceAuto::mqtt_control(const std::string &command, int service, int value) {
  // Main-loop only. Validate every element of a compound write before
  // handing it to the same native path used by the local control page.
  if(!online() || rebooting_ || migration_required_ ||
     (command!="service" && service!=-1) || command=="target_x10" ||
     !validate_portal_control_(command,service,value))return false;
  const bool off=(command=="power" || command=="mode") && value==0;
  if(profile()==Profile::TAI_AC || profile()==Profile::TAI_DEHUM) {
    const bool dh=profile()==Profile::TAI_DEHUM;
    const auto writable=[&](int id) {
      return service_writable(state_,capabilities_,uint8_t(id));
    };
    size_t needed=0;
    const auto require=[&](int id) {
      if(!writable(id))return false;
      // enqueue_ replaces a matching service in place.
      for(const auto &frame:commands_)
        if(frame.size()==6 && frame[1]==(dh?4:1) && frame[2]==(0x80|id))return true;
      ++needed;
      return true;
    };
    if(command=="power" || off) {
      if(!require(0))return false;
    } else if(command=="mode") {
      if(!require(1) || !require(0))return false;
    } else if(command=="target") {
      if(!require(3))return false;
    } else if(command=="fan") {
      if(dh ? (!require(14) || !require(0)) : !require(2))return false;
    } else if(command=="vertical" || command=="horizontal") {
      const int flag=command=="vertical"?14:16;
      if(!writable(flag) && !writable(flag+1))return false;
      if(writable(flag))require(flag);
      if(writable(flag+1))require(flag+1);
    } else if(command=="service") {
      if(!require(service))return false;
    } else return false;
    // OFF replaces the entire queue. Never accept a partial mode/fan pair.
    if(!off && commands_.size()+needed>8)return false;
  } else if(!off && commands_.size()>=8)return false;
  if(command=="target" && profile()==Profile::S21_AC) {
    // S21 D1 in DRY carries the 0x80 sentinel instead of a setpoint.
    uint8_t mode=state_.s21_raw[1];
    const auto pending=[&](const std::vector<uint8_t> &f) {
      if(f.size()==9 && f[1]=='D' && f[2]=='1')mode=f[4];
    };
    if(waiting_ && purpose_==Purpose::WRITE)pending(request_);
    if(!commands_.empty())pending(commands_.back());
    if(mode=='2')return false;
  }
  return portal_control(command,service,value);
}
bool ApplianceAuto::portal_control(const std::string &command, int service, int value) {
  if (!control_allowed_() || !validate_portal_control_(command, service, value)) return false;
  if(command=="fan" && is_gree_midea(profile())) {
    const int fixed=ac_bus_.fixed_fan(profile(),state_.ac_mode);
    if(fixed>=0 && value!=fixed)return false;
  }
  if(profile()==Profile::FUJITSU_AC) {
    if(command=="service"||command=="vertical"||command=="horizontal"){
      const int id=command=="service"?service:command=="vertical"?14:16;
      if(!fujitsu::available(state_,capabilities_,id))return false;
    }
    if(command=="mode"&&value==0){request_power(false);return true;}
    if(command=="fan"||command=="mode"||command=="target"||command=="target_x10") {
      const float target=command=="target_x10"?value/10.f:command=="target"?float(value):NAN;
      const bool ok=fujitsu_control_(command=="mode"?1:-1,command=="mode"?value:-1,target,command=="fan"?value:-1);
      if(ok)generation_.fetch_add(1);
      return ok;
    }
  }
  if(command=="service"&&service==beeper_service(profile())&&
     !beeper_writable(profile(),state_,capabilities_))return false;
  // Mutable capability state is checked here on the main loop, never by HTTP.
  if(profile()==Profile::MHI_AC && command=="horizontal" && !long_mhi()) return false;
  if ((is_gree_midea(profile()) || profile()==Profile::CN105_AC || profile()==Profile::X50_AC) &&
      (command=="vertical" || command=="horizontal") &&
      !state_.value_valid[command=="horizontal" ? 16 : 14]) return false;
  if (capabilities_.known) {
    if (command == "service" && !service_writable(state_, capabilities_, uint8_t(service))) return false;
    if ((command == "vertical" || command == "horizontal") &&
        !service_writable(state_, capabilities_, command == "horizontal" ? 16 : 14) &&
        !service_writable(state_, capabilities_, command == "horizontal" ? 17 : 15)) return false;
  }
  if (command == "power") {
    request_power(value != 0);
    return true;
  }
  if (command == "mode" && is_ac(profile()) && valid_mode(value)) {
    request_climate(value, NAN); return true;
  }
  if (command == "target" && is_ac(profile()) && value >= 16 && value <= 30) {
    request_climate(-1, float(value)); return true;
  }
  if (command == "fan") {
    const int max = is_ac(profile()) ? 3 : profile() == Profile::TAI_DEHUM ? 4 : -1;
    const int min = is_ac(profile()) ? 0 : 1;
    if (value < min || value > max) return false;
    // Portal AC 0 means Auto; native/Matter Fan 0 means Off. Keep those
    // meanings separate so changing fan speed never changes AC power.
    if (is_ac(profile())) request_climate(-1, NAN, value);
    else request_fan(value);
    return true;
  }
  if (command == "vertical" && is_ac(profile()) && (value == 0 || value == 1)) {
    request_swing(false, value != 0); return true;
  }
  if (command == "horizontal" && is_ac(profile()) && (value == 0 || value == 1)) {
    request_swing(true, value != 0); return true;
  }
  if (command == "service" && service >= 0 && service < 0x80 && value >= 0 && value <= 0xfffe) {
    const uint16_t raw = beeper_inverted(profile(), uint8_t(service)) ? service_switch_raw(profile(), uint8_t(service), value != 0) : uint16_t(value);
    request_service(uint8_t(service), raw); return true;
  }
  return false;
}
bool ApplianceAuto::validate_portal_control_(const std::string &command, int service, int value) const {
  const bool ac = is_ac(profile());
  const bool dh = profile() == Profile::TAI_DEHUM;
  if (!ac && !dh) return false;
  if (command == "power") return value == 0 || value == 1;
  if(profile()==Profile::FUJITSU_AC){
    if(command=="target_x10")return value>=160&&value<=300&&value%5==0;
    if(command=="fan")return value>=0&&value<=4;
    if(command=="vertical"||command=="horizontal")return value==0||value==1;
    if(command=="service")return (service==26||service==27)&&(value==0||value==1);
  }
  if (command == "mode") return ac && valid_mode(value);
  if (command == "target") return ac && value >= 16 && value <= 30;
  if (command == "fan") return value >= (ac ? 0 : 1) && value <= (ac ? 3 : 4);
  if (command == "vertical" || command == "horizontal")
    return (is_gree_midea(profile()) || profile() == Profile::TAI_AC || profile()==Profile::MHI_AC || profile()==Profile::CN105_AC || (profile()==Profile::X50_AC && command=="vertical")) && (value == 0 || value == 1);
  if (command != "service" || value < 0) return false;
  if (profile() == Profile::TAI_AC) {
    switch (service) {
      case 5: case 8: case 18: case 23: case 24: case 26: case 27: case 30: case 32: case 57:
        return value <= 1;
      case 6: case 11: case 12: return value <= 1440;
      default: return false;
    }
  }
  if (dh) {
    switch (service) {
      case 1: return value <= 9;
      case 3: return value >= 40 && value <= 70;
      case 4: return value <= 15;
      case 14: return value <= 4;
      case 8: case 19: case 20: case 22: case 24: case 41: return value <= 1;
      default: return false;
    }
  }
  return false;
}
void ApplianceAuto::request_climate(int mode,float target,int fan) {
  if(!is_ac(profile()) || !control_allowed_() || (mode!=-1 && !valid_mode(mode)) ||
     fan < -1 || fan>(profile()==Profile::FUJITSU_AC?4:3)) return;
  if(std::isfinite(target) && !temperature_valid(target)) return;
  if (mode==0) {
    pending_mode_=-1; target_dirty_=false;
    pending_fan_.store(-1); pending_swing_.store(-1);
  }
  generation_.fetch_add(1);
  if(is_gree_midea(profile())) {
    ac_bus_.pending.merge({mode<0?-1:int(mode>0),mode,target,fan}); return;
  }
  if(profile()==Profile::FUJITSU_AC) {
    if(mode==0)commands_.clear();
    fujitsu_control_(mode<0?-1:int(mode!=0),mode,target,fan);return;
  }
  if(profile()==Profile::MHI_AC) {
    mhi::submit({mode<0?-1:int(mode>0),mode,target,fan}); return;
  }
  if(profile()==Profile::X50_AC) {
    if(mode==0)commands_.clear();
    if(mode!=-1||std::isfinite(target))
      enqueue_(x50_control(mode<0?-1:mode==0?0:1,mode>0?mode:-1,mode==0?NAN:target,x50_control_mode_()));
    if(mode!=0&&fan>=0)enqueue_(x50_fan_swing(x50_control_mode_(),fan,-1,state_.x50_vane));
    return;
  }
  if(profile()==Profile::CN105_AC) {
    if(mode==0) commands_.clear();
    enqueue_(cn_control(mode<0?-1:mode==0?0:1,mode>0?mode:-1,mode==0?NAN:target,mode==0?-1:fan,-1,-1,state_)); return;
  }
  const Mode m=mode<0 ? state_.mode : static_cast<Mode>(mode);
  if(profile()==Profile::TAI_AC) {
    if(mode==0) { commands_.clear(); enqueue_(tai_request(1,0x80,0)); return; }
    if(mode>0) enqueue_(tai_request(1,0x81,tai_mode(m)));
    if(std::isfinite(target)) enqueue_(tai_request(1,0x83,std::lround(target)));
    if(fan>=0) { const uint8_t map[]{0,2,3,4}; enqueue_(tai_request(1,0x82,map[fan])); }
    if(mode>0) enqueue_(tai_request(1,0x80,1));
  } else {
    auto p=state_.s21_raw;
    // A subsequent target/fan-only request must preserve a pending mode/power change.
    const std::vector<uint8_t> *pending=nullptr;
    if(waiting_ && purpose_==Purpose::WRITE) pending=&request_;
    if(!commands_.empty()) pending=&commands_.back();
    if(pending && pending->size()==9 && (*pending)[1]=='D' && (*pending)[2]=='1')
      std::copy_n(pending->begin()+3,4,p.begin());
    if(mode==0) p[0]='0';
    else {
      if(mode>0) { p[0]='1'; p[1]=s21_mode(m); }
      if(p[1]=='2') p[2]=0x80; // native dry sentinel, not a temperature
      else if(std::isfinite(target)) p[2]=uint8_t(std::lround(target)*2+28);
      else if(mode>0 && (p[2]==0 || p[2]>=0x80)) p[2]=uint8_t(std::lround(cool_target_)*2+28);
      if(fan>=0) { const uint8_t map[]{'A','3','5','7'}; p[3]=map[fan]; }
    }
    enqueue_(s21_request('D','1',std::vector<uint8_t>(p.begin(),p.end())));
  }
}
bool ApplianceAuto::read_bridge_state(State &out) const {
  if (!online()) return false;
  out = state_;
  if ((wire_s21_ || wire_cn105_ || wire_x50_) && uint32_t(millis() - temperature_ms_) >= 20000)
    out.temperature = NAN;
  return true;
}
bool ApplianceAuto::request_external_control(int power, int mode, float target, int fan) {
  if (!control_allowed_() || power < -1 || power > 1) return false;
  if ((profile() == Profile::TAI_AC || profile() == Profile::TAI_DEHUM) && capabilities_.known) {
    auto writable = [this](uint8_t id) { return capabilities_.present[id] && capabilities_.writable[id]; };
    if (power >= 0 && !writable(0)) return false;
    if (power != 0 && profile() == Profile::TAI_AC &&
        ((mode > 0 && !writable(1)) || (std::isfinite(target) && !writable(3)) || (fan >= 0 && !writable(2)))) return false;
  }
  if (power == 0) { request_power(false); return true; }
  if (profile() == Profile::TAI_DEHUM) {
    if (mode != -1 || !std::isnan(target) || fan < -1 || fan > 4) return false;
    if (fan < 0) {
      if (power == 1) request_power(true);
      return true;
    }
    // A masked 12G fan command is independent of power. request_fan(0)
    // means Off for the native fan, so write 0x0E directly, including Auto.
    // 0x08 controls the louver independently and must remain untouched.
    if (!service_writable(state_,capabilities_,14)) {
      if(power==1)request_power(true);
      return power==1;
    }
    // Size the whole operation before enqueueing any part. A newer fan
    // selection supersedes unsent auto/level settings, never an unrelated write.
    const auto fan_cmd=[](const auto &cmd){
      return cmd.size()==6 && cmd[1]==4 && cmd[2]==0x8e;
    };
    size_t occupied=0;
    bool power_queued=false;
    for(const auto &cmd:commands_) {
      if(fan_cmd(cmd))continue;
      if(cmd.size()==6 && cmd[1]==4 && cmd[2]==0x80)power_queued=true;
      ++occupied;
    }
    if(occupied+size_t(power==1 && !power_queued)+1>8)return false;
    commands_.erase(std::remove_if(commands_.begin(),commands_.end(),fan_cmd),commands_.end());
    pending_fan_.store(-1);
    if(power==1)request_power(true);
    request_service(14,uint16_t(fan));
    return true;
  }
  if (!is_ac(profile()) || (mode != -1 && (!valid_mode(mode) || mode == 0)) ||
      (!std::isnan(target) && !temperature_valid(target)) || fan < -1 || fan > 3) return false;
  if (power == -1 && mode == -1 && std::isnan(target) && fan == -1) return true;
  const size_t needed = profile() == Profile::TAI_AC ?
      size_t(mode > 0) + size_t(std::isfinite(target)) + size_t(fan >= 0) + size_t(power == 1) :
      profile() == Profile::X50_AC ? 2U : 1U;
  if (commands_.size() + needed > 8) return false;
  // A later external write supersedes an earlier delayed Matter write only
  // for the same fields. Unrelated settings retain their existing workflow.
  if (mode > 0 || (power == 1 && pending_mode_ == 0)) pending_mode_ = -1;
  if (std::isfinite(target)) target_dirty_ = false;
  if (fan >= 0) pending_fan_.store(-1);
  generation_.fetch_add(1);
  if (is_gree_midea(profile())) {ac_bus_.pending.merge({power,mode,target,fan});return true;}
  if (profile()==Profile::FUJITSU_AC)return fujitsu_control_(power,mode,target,fan);
  if (profile() == Profile::TAI_AC) {
    if (mode > 0) enqueue_(tai_request(1, 0x81, tai_mode(static_cast<Mode>(mode))));
    if (std::isfinite(target)) enqueue_(tai_request(1, 0x83, std::lround(target)));
    if (fan >= 0) { const uint8_t map[]{0, 2, 3, 4}; enqueue_(tai_request(1, 0x82, map[fan])); }
    if (power == 1) enqueue_(tai_request(1, 0x80, 1));
  } else if(profile()==Profile::MHI_AC) {
    mhi::submit({power,mode,target,fan});
  } else if (profile() == Profile::CN105_AC) {
    auto frame = cn_control(power, mode, target, fan, -1, -1, state_);
    if (!frame.empty() && std::isfinite(target) && state_.cn_temp_b) {
      frame[19] = uint8_t(std::lround(target * 2) + 128);
      frame.back() = 0; frame.back() = cn_sum(frame);
    }
    enqueue_(std::move(frame));
  } else if (profile() == Profile::X50_AC) {
    if (power >= 0 || mode > 0 || std::isfinite(target))
      enqueue_(x50_control(power, mode, target, x50_control_mode_()));
    if (fan >= 0) enqueue_(x50_fan_swing(x50_control_mode_(), fan, -1, state_.x50_vane));
  } else {
    auto p = state_.s21_raw;
    const std::vector<uint8_t> *pending = nullptr;
    if (waiting_ && purpose_ == Purpose::WRITE) pending = &request_;
    if (!commands_.empty()) pending = &commands_.back();
    if (pending && pending->size() == 9 && (*pending)[1] == 'D' && (*pending)[2] == '1')
      std::copy_n(pending->begin() + 3, 4, p.begin());
    if (power >= 0) p[0] = power ? '1' : '0';
    if (mode > 0) p[1] = s21_mode(static_cast<Mode>(mode));
    if (p[1] == '2') p[2] = 0x80;
    else if (std::isfinite(target)) p[2] = uint8_t(std::lround(target * 2) + 28);
    else if (mode > 0 && (p[2] == 0 || p[2] >= 0x80)) p[2] = uint8_t(std::lround(cool_target_ * 2) + 28);
    if (fan >= 0) { const uint8_t map[]{'A', '3', '5', '7'}; p[3] = map[fan]; }
    enqueue_(s21_request('D', '1', std::vector<uint8_t>(p.begin(), p.end())));
  }
  return true;
}
void ApplianceAuto::matter_mode(uint64_t mode) {
  if(!matter_->ready() || !is_ac(profile()) || !control_allowed_() || mode>8 || !valid_mode(mode)) return;
  generation_.fetch_add(1);
  pending_mode_=mode; climate_due_=millis()+80;
}
void ApplianceAuto::matter_target(bool heating,int64_t value) {
  if(!matter_->ready() || !is_ac(profile()) || !control_allowed_() || value<1600 || value>3000) return;
  generation_.fetch_add(1);
  (heating ? heat_target_ : cool_target_)=value/100.0f;
  last_target_heating_=heating;
  target_dirty_=true; climate_due_=millis()+80;
}
Status ApplianceAuto::HandleStep(FC::StepDirectionEnum,bool,bool) { return Status::UnsupportedCommand; }
void ApplianceAuto::OnFanDriveStateChanged(const FC::FanDriveState &s) {
  if(reporting_ || !matter_ || !matter_->ready()) return;
  if (s.mode == FC::FanModeEnum::kOff) {
    generation_.fetch_add(1); pending_fan_.store(0); return;
  }
  if (s.mode == FC::FanModeEnum::kAuto || s.mode == FC::FanModeEnum::kSmart) {
    generation_.fetch_add(1); pending_fan_.store(5); return;
  }
  if (s.speedSetting.IsNull()) return;
  const int speed=s.mode==FC::FanModeEnum::kOn ? (profile()==Profile::TAI_DEHUM ? 4 : 3) : s.speedSetting.Value();
  if(speed<=4) { generation_.fetch_add(1); pending_fan_.store(speed); }
}
void ApplianceAuto::OnRockSettingChanged(chip::BitMask<FC::RockBitmap> value) {
  if (reporting_ || !is_ac(profile())) return;
  generation_.fetch_add(1);
  pending_swing_.store(value.Has(FC::RockBitmap::kRockUpDown) ? 1 : 0);
}
void ApplianceAuto::publish_state_(const State &s) {
  state_=s;
  if (profile() == Profile::TAI_AC) {
    if (s.value_valid[15] && s.values[15] > 0) last_vertical_level_=s.values[15];
    if (s.value_valid[17] && s.values[17] > 0) last_horizontal_level_=s.values[17];
  }
  publish_service_entities_(s);
  if (ac_fan_ != nullptr && is_ac(profile())) {
    ac_fan_->state=s.power;
    ac_fan_->speed=s.speed == 0 ? 0 : s.speed <= 2 ? 1 : s.speed == 3 ? 2 : 3;
    ac_fan_->publish_state();
  }
  if(profile()==Profile::TAI_DEHUM) {
    // The fixed-speed Fan interfaces reserve 0 for Off. Keep their last
    // fixed level on Auto. The raw number and 12G report the actual 0.
    fan_->state=s.power;
    if(s.speed) fan_->speed=s.speed;
    else if(s.power && fan_->speed<1) fan_->speed=1;
    fan_->publish_state();
  } else {
    climate_->mode=native_mode(s.mode); climate_->target_temperature=s.target; climate_->current_temperature=s.temperature;
    climate_->fan_mode=s.speed==0 ? CLIMATE_FAN_AUTO : profile()==Profile::FUJITSU_AC && s.speed==1 ? CLIMATE_FAN_QUIET :
        s.speed<=(wire_s21_?2:2) ? CLIMATE_FAN_LOW : s.speed<=(wire_s21_?3:3) ? CLIMATE_FAN_MEDIUM : CLIMATE_FAN_HIGH;
    if (is_gree_midea(profile()) || profile()==Profile::FUJITSU_AC || profile() == Profile::TAI_AC || profile()==Profile::MHI_AC || profile()==Profile::CN105_AC || profile()==Profile::X50_AC) {
      const bool vertical=swing_state(s,false)==1, horizontal=swing_state(s,true)==1;
      climate_->swing_mode=vertical ? (horizontal ? CLIMATE_SWING_BOTH : CLIMATE_SWING_VERTICAL) :
                                   (horizontal ? CLIMATE_SWING_HORIZONTAL : CLIMATE_SWING_OFF);
    }
    climate_->publish_state();
    if(!target_dirty_ && pending_mode_<0 && temperature_valid(s.target)) {
      // Preserve dual Matter setpoints in AUTO until the physical target changes.
      if(s.mode!=Mode::AUTO || !std::isfinite(last_target_) || std::fabs(last_target_-s.target)>=0.5f)
        heat_target_=cool_target_=s.target;
      last_target_=s.target;
    }
  }
  if(matter_->ready() && commands_.empty() && !ac_bus_.busy() && pending_mode_<0 && !target_dirty_ && !report_queued_.exchange(true)) {
    report_state_=s; report_generation_=generation_.load();
    if(profile()==Profile::TAI_DEHUM && s.power && !s.speed)report_state_.speed=fan_->speed;
    report_heat_=heat_target_; report_cool_=cool_target_;
    chip::DeviceLayer::SystemLayer().ScheduleLambda([this](){
      report_matter_(report_state_,report_generation_,report_heat_,report_cool_);
      report_queued_.store(false);
    });
  }
}
void ApplianceAuto::publish_service_entities_(const State &s) {
  if(profile()==Profile::FUJITSU_AC || is_gree_midea(profile())) {
    for(auto *entity:service_switches_) {
      const auto id=entity->service_id();
      if(entity->ac_switch() && (fu_supports(id) || (is_gree_midea(profile()) && (id==14 || id==16)))
          && s.value_valid[id])entity->publish_value(s.values[id]);
    }
    return;
  }
  if (profile()!=Profile::TAI_AC && profile()!=Profile::TAI_DEHUM) return;
  for (auto *entity : service_switches_) {
    const uint8_t service = entity->service_id();
    if (profile() == Profile::TAI_AC && (service == 14 || service == 16)) {
      const int value=swing_state(s,service == 16);
      if(value>=0) entity->publish_value(value);
      continue;
    }
    if (s.value_valid[service]) entity->publish_value(s.values[service]);
  }
  for (auto *entity : service_numbers_) {
    const uint8_t service = entity->service_id();
    if (s.value_valid[service]) entity->publish_value(s.values[service]);
  }
  for (auto *entity : service_binary_sensors_) {
    const uint8_t service = entity->service_id();
    if (s.value_valid[service]) entity->publish_value(s.values[service]);
    else entity->invalidate_state();
  }
  for (auto *entity : service_selects_) {
    const uint8_t service = entity->service_id();
    if (s.value_valid[service]) entity->publish_value(s.values[service]);
  }
  for (auto *entity : service_sensors_) {
    const uint8_t service = entity->service_id();
    if (s.value_valid[service]) entity->publish_value(s.values[service]);
    else entity->publish_state(NAN);
  }
}
void ApplianceAuto::report_matter_(State s,uint32_t generation,float heat,float cool) {
  if(generation!=generation_.load() || pending_fan_.load()>=0 || pending_swing_.load()>=0) return;
  if(profile()==Profile::TAI_DEHUM) {
    auto *base=esp_matter::data_model::provider::get_instance().registry().Get({4,FC::Id});
    if(!base) return;
    auto *server=static_cast<chip::app::Clusters::FanControlCluster *>(base);
    const uint8_t speed=s.power ? (s.speed ? s.speed : 1) : 0;
    reporting_=true; server->SetSpeedSetting(chip::app::DataModel::MakeNullable(speed));
    server->SetSpeedCurrent(speed); server->SetPercentCurrent(speed*25); reporting_=false;
  } else {
    // AC FanControl is part of thermostat endpoint 1, matching the working
    // BC7215 bridge. Keeping it on the same endpoint is required for HA to
    // expose the swing control with the air-conditioner entity.
    auto *fan_base=esp_matter::data_model::provider::get_instance().registry().Get({1,FC::Id});
    if (fan_base != nullptr) {
      auto *fan_server=static_cast<chip::app::Clusters::FanControlCluster *>(fan_base);
      const uint8_t mode = !s.power ? 0 : s.speed == 0 ? 5 :
          s.speed <= 2 ? 1 : s.speed == 3 ? 2 : 3;
      // In Auto the appliance reports the setting (0), not the actual RPM.
      // Only use a level confirmed by the appliance, never a pending write.
      // The optional slider projection avoids a null setting on Apple Home.
      // Keep the physical Auto, ESPHome, MQTT and portal states unchanged.
      if (mode >= 1 && mode <= 3) matter_ac_last_level_ = mode;
      const uint8_t speed = s.power ? matter_ac_last_level_ : 0;
      const uint8_t display_mode = mode == 5 && apple_fan_compat_.load() ? speed : mode;
      matter::MatterLocalReportGuard local_report;
      reporting_=true;
      fan_server->SetFanMode(static_cast<FC::FanModeEnum>(display_mode));
      // Native Auto requires null settings. Never write a speed in that mode.
      if (display_mode != 5) fan_server->SetSpeedSetting(chip::app::DataModel::MakeNullable(speed));
      fan_server->SetSpeedCurrent(speed);
      // Match FanControlCluster::ApplySpeedSettingChanged (floor, not round).
      // 67% is already High for a three-speed controller.
      fan_server->SetPercentCurrent(static_cast<uint8_t>(speed * 100 / 3));
      chip::BitMask<FC::RockBitmap> rock;
      if (swing_state(s,false) == 1)
        rock.Set(FC::RockBitmap::kRockUpDown);
      fan_server->SetRockSetting(rock);
      reporting_=false;
    }
    // Run this report as one Matter-task work item; no nested stale work queue.
    matter::set_attribute_value_now(1,0x0201,0x001c,uint64_t(s.mode));
    matter::set_attribute_value_now(1,0x0201,0x0019,int64_t(0));
    if(std::isfinite(s.temperature)) matter::set_attribute_value_now(1,0x0201,0x0000,int64_t(std::lround(s.temperature*100)));
    else {
      auto unknown=esp_matter_nullable_int16(nullable<int16_t>());
      esp_matter::attribute::update(1,0x0201,0x0000,&unknown);
    }
    if(temperature_valid(s.target)) {
      matter::set_attribute_value_now(1,0x0201,0x0011,int64_t(std::lround(cool*100)));
      matter::set_attribute_value_now(1,0x0201,0x0012,int64_t(std::lround(heat*100)));
    }
  }
}
void ApplianceAuto::loop() {
  if(rebooting_ || migration_required_) return;
  const bool spi=mhi_loop_();
  if(spi && !online_) return;
  if(!spi) receive_();
  const uint32_t now=millis();
  const int fan=pending_fan_.exchange(-1);
  if(fan==5) matter_fan_mode(5);
  else if(fan>=0) request_fan(fan);
  const int swing=pending_swing_.exchange(-1);
  if (swing>=0) request_vertical_swing(swing!=0);
  if((pending_mode_>=0 || target_dirty_) && int32_t(now-climate_due_)>=0) {
    const int m=pending_mode_>=0 ? pending_mode_ : int(state_.mode);
    float t=NAN;
    if(target_dirty_) {
      const float step=profile()==Profile::FUJITSU_AC?2.f:1.f;
      const float requested=m==1 ? (heat_target_+cool_target_)/2 :
        (m==4 || (m==0 && last_target_heating_)) ? heat_target_ : cool_target_;
      t=std::round(requested*step)/step;
    }
    request_climate(pending_mode_,t); pending_mode_=-1; target_dirty_=false;
  }
  if(spi) return;
  if(waiting_ || int32_t(now-next_ms_)<0) return;
  if(phase_!=Phase::READY) { probe_next_(); return; }
  if(candidate_==ac_uart::FUJITSU){fujitsu_next_();return;}
  if(!online_ || uint32_t(now-last_status_ms_)>=15000) { begin_probe_(candidate_); return; }
  if(ac_uart::selected(candidate_)){ac_uart_next_();return;}
  if(send_handshake_beeper_())return;
  if(!commands_.empty()) {
    auto cmd=std::move(commands_.front()); commands_.pop_front(); send_(std::move(cmd),Purpose::WRITE);
  } else if(last_poll_ms_==0 || uint32_t(now-last_poll_ms_)>=5000) poll_();
}
static std::string quote(const std::string &s) {
  std::string r="\""; for(unsigned char c:s) { if(c=='"' || c=='\\') r+='\\'; if(c>=32) r+=char(c); } return r+'"';
}
void ApplianceAuto::snapshot_(const char *status) {
  control_ready_.store(control_allowed_());
  // Candidate names are not observations. Only expose a confirmed profile.
  const StoredProfile unknown{};
  const auto &p=configured() ? stored_ : (std::strcmp(status,"identified_restarting")==0 ? detected_ : unknown);
  const char *protocol=p.type==Profile::GREE_AC ? "Gree" : p.type==Profile::MIDEA_AC ? "Midea" :
      p.type==Profile::FUJITSU_AC ? "Fujitsu TFSXW1" : p.type==Profile::MHI_AC ? "MHI CNS SPI" : p.type==Profile::X50_AC ? "Daikin X50A" : p.type==Profile::CN105_AC ? "Mitsubishi CN105" : p.type==Profile::S21_AC ? "Daikin S21" : p.type==Profile::UNKNOWN ? "Unknown" : "TaiSEIA";
  const char *kind=p.type==Profile::TAI_DEHUM ? "dehumidifier" : is_ac(p.type) ? "air_conditioner" : "unknown";
  std::string temperature="null";
  if(online() && is_ac(profile()) && std::isfinite(state_.temperature) &&
     (!(wire_s21_ || wire_cn105_ || wire_x50_) || uint32_t(millis()-temperature_ms_)<20000)) {
    char value[24]; std::snprintf(value,sizeof(value),"%.1f",double(state_.temperature));
    temperature=value;
  }
    auto service_json = [this](uint8_t id) {
    return state_.value_valid[id] ? std::to_string(state_.values[id]) : "null";
  };
  std::string target = std::isfinite(state_.target) ? std::to_string(state_.target) : "null";
  const int vertical=swing_state(state_, false), horizontal=swing_state(state_, true);
  const auto nullable_bool = [](int value) { return value < 0 ? std::string("null") : std::to_string(value); };
  std::string supported="null", writable="null";
  if (capabilities_.known) {
    supported="["; writable="[";
    for (size_t id=0; id<128; ++id) {
      if (capabilities_.present[id]) { if(supported.size()>1) supported+=","; supported+=std::to_string(id); }
      if (capabilities_.present[id] && capabilities_.writable[id]) { if(writable.size()>1) writable+=","; writable+=std::to_string(id); }
    }
    supported+="]"; writable+="]";
  }
  std::string s="{\"status\":"+quote(status)+",\"type\":"+quote(kind)+",\"protocol\":"+quote(protocol)+
      ",\"mhi_frame_bytes\":"+std::to_string(mhi_bytes_)+
      ",\"ac_mode\":"+std::to_string(int(state_.ac_mode))+
      ",\"fixed_fan\":"+std::to_string(ac_bus_.fixed_fan(profile(),state_.ac_mode))+
      ",\"fujitsu_read_only\":false"+
      ",\"fujitsu_mode\":"+std::to_string(int(state_.fu_mode))+
      ",\"fujitsu_locked\":"+(fujitsu::locked(state_)?"true":"false")+
      ",\"outdoor_temperature\":"+(online()&&profile()==Profile::FUJITSU_AC&&std::isfinite(state_.fu_outdoor)?std::to_string(state_.fu_outdoor):"null")+
      ",\"brand\":"+quote(p.brand)+",\"model\":"+quote(p.model)+",\"online\":"+(online()?"true":"false")+
      ",\"locked\":"+(configured()?"true":"false")+",\"inverted\":"+(p.inverted?"true":"false")+
      ",\"return_air_temperature\":"+temperature+
      ",\"power\":"+(state_.power?"true":"false")+
      ",\"mode\":"+std::to_string(int(state_.mode))+
      ",\"speed\":"+std::to_string(unsigned(state_.speed))+
      ",\"target\":"+target+
      ",\"beeper_available\":"+(beeper_writable(profile(),state_,capabilities_)?"true":"false")+
      ",\"vertical_swing\":"+nullable_bool(vertical)+
      ",\"horizontal_swing\":"+nullable_bool(horizontal)+
      ",\"vertical_swing_available\":"+(profile()==Profile::FUJITSU_AC ? (fujitsu::available(state_,capabilities_,14)?"true":"false") : (is_gree_midea(profile()) || profile()==Profile::TAI_AC || profile()==Profile::MHI_AC || profile()==Profile::CN105_AC || profile()==Profile::X50_AC) &&
        (profile()==Profile::MHI_AC||service_writable(state_,capabilities_,14)||service_writable(state_,capabilities_,15)) ? "true" : "false")+
      ",\"horizontal_swing_available\":"+(profile()==Profile::FUJITSU_AC ? (fujitsu::available(state_,capabilities_,16)?"true":"false") : (is_gree_midea(profile()) || profile()==Profile::TAI_AC || profile()==Profile::MHI_AC || profile()==Profile::CN105_AC) &&
        (service_writable(state_,capabilities_,16)||service_writable(state_,capabilities_,17)) ? "true" : "false")+
      ",\"supported_services\":"+supported+",\"writable_services\":"+writable+
      // Keep the portal telemetry aligned with the upstream TaiSEIA service
      // IDs used by the ESPHome entities.
      ",\"energy_raw\":"+service_json(40)+
      ",\"tank_full\":"+service_json(10)+
       ",\"services\":{\"1\":"+service_json(1)+",\"3\":"+service_json(3)+",\"4\":"+service_json(4)+
       ",\"10\":"+service_json(10)+
      ",\"5\":"+service_json(5)+",\"6\":"+service_json(6)+",\"8\":"+service_json(8)+
      ",\"11\":"+service_json(11)+",\"12\":"+service_json(12)+",\"14\":"+service_json(14)+
      ",\"15\":"+service_json(15)+",\"16\":"+service_json(16)+",\"17\":"+service_json(17)+",\"19\":"+service_json(19)+",\"20\":"+service_json(20)+
      ",\"22\":"+service_json(22)+",\"23\":"+service_json(23)+",\"24\":"+service_json(24)+
      ",\"26\":"+service_json(26)+",\"27\":"+service_json(27)+",\"30\":"+service_json(30)+
      ",\"32\":"+service_json(32)+",\"41\":"+service_json(41)+",\"57\":"+service_json(57)+"}}";
  { LockGuard lock(snapshot_mutex_); snapshot_json_=std::move(s); }
  if(status_sensor_ && status_sensor_->state!=status) status_sensor_->publish_state(status);
  if(protocol_sensor_ && protocol_sensor_->state!=protocol) protocol_sensor_->publish_state(protocol);
}
std::string ApplianceAuto::status_json() { LockGuard lock(snapshot_mutex_); return snapshot_json_; }
void ApplianceAuto::dump_config() {
  ESP_LOGCONFIG(TAG,"Universal 0.7.13 D17 (Mijia TX6/RX7): TaiSEIA SA 1/4 + Daikin S21/X50A + Mitsubishi CN105 + MHI CNS SPI + Fujitsu TFSXW1 + Gree + Midea + Mijia bridge; profile=%u",unsigned(profile()));
  ESP_LOGCONFIG(TAG,"Auto-detection uses read queries only. Four-speed dehumidifier profile.");
}
} // namespace


namespace esphome::appliance_auto {
uint8_t ApplianceAuto::x50_control_mode_() const {
  uint8_t mode=state_.x50_mode;
  if(waiting_&&purpose_==Purpose::WRITE&&request_.size()==23&&request_[1]==0xca&&(request_[6]&16))
    mode=request_[6]&7;
  for(const auto &f:commands_)if(f.size()==23&&f[1]==0xca&&(f[6]&16))mode=f[6]&7;
  return mode;
}
void ApplianceAuto::x50_telemetry_(uint8_t cmd) {
  const uint32_t generation=generation_.load();
  set_timeout("x50_telemetry",150,[this,cmd,generation](){
    if(generation==generation_.load()&&!waiting_&&commands_.empty()&&phase_==Phase::READY&&wire_x50_)
      send_(x50_query(cmd),Purpose::TEMPERATURE);
  });
}
} // namespace
