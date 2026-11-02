"""Exercise the actual Matter Wi-Fi policy methods with a fake radio/scheduler.

This verifies host-side policy and event wiring, not BLE/Thread radio behavior.
Use --emit PATH on hosts without a C++ compiler, then compile that emitted file
with: g++ -std=c++17 -Wall -Wextra -Werror PATH -o wifi-policy-test
"""
import argparse
from pathlib import Path
import shutil
import subprocess
import tempfile


ROOT = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser()
parser.add_argument("--emit", type=Path)
args = parser.parse_args()
source = (ROOT / "universal_c6_components/matter/matter_component.cpp").read_text(encoding="utf-8")
header = (ROOT / "universal_c6_components/matter/matter_component.h").read_text(encoding="utf-8")
yaml = (ROOT / "Universal-C6-Pairing.yaml").read_text(encoding="utf-8")


def event_body(name):
    return source.split(f"case chip::DeviceLayer::DeviceEventType::{name}:", 1)[1].split("    break;", 1)[0]


assert "request_wifi_pause_()" in event_body("kCommissioningSessionStarted")
assert "request_wifi_pause_()" in event_body("kCommissioningComplete")
assert "request_wifi_resume_()" not in event_body("kCommissioningComplete")
assert "request_wifi_resume_()" in event_body("kFailSafeTimerExpired")
assert "wifi_pause_started_ms_" not in source + header
assert "180000UL" not in source
setup = source.split("void MatterComponent::setup()", 1)[1].split("void MatterComponent::loop()", 1)[0]
assert "global_appliance->configured()" in setup
assert "global_appliance->online()" not in setup
reset = source.split("void MatterComponent::factory_reset_all()", 1)[1].split("void MatterComponent::refresh_pairing_state()", 1)[0]
assert "global_preferences->reset()" in reset and "this->factory_reset()" in reset
assert "min_length: 10s" in yaml and "id(matter_bridge).factory_reset_all()" in yaml
assert "min_length: 3s" not in yaml

methods = "void MatterComponent::loop()" + source.split("void MatterComponent::loop()", 1)[1].split("void MatterComponent::factory_reset()", 1)[0]
prefix = r'''
#include <atomic>
#include <cassert>
#include <functional>
#include <iostream>
#include <utility>
#include <vector>
#define USE_WIFI
#define ESP_LOGI(...) ((void)0)
namespace wifi {
struct Radio {
  bool disabled = false;
  int disables = 0, enables = 0;
  bool is_disabled() const { return disabled; }
  void disable() { disabled = true; ++disables; }
  void enable() { disabled = false; ++enables; }
};
Radio *global_wifi_component;
}
class MatterComponent {
 public:
  bool pause_wifi_during_commissioning_ = true;
  std::atomic<bool> commissioned_{false}, wifi_paused_{false}, wifi_pause_requested_{false};
  std::atomic<bool> wifi_pause_pending_{false}, wifi_resume_pending_{false};
  std::vector<std::function<void()>> callbacks;
  bool commissioned() const { return commissioned_.load(); }
  void defer(std::function<void()> fn) { callbacks.push_back(std::move(fn)); }
  void drain() {
    while (!callbacks.empty()) {
      auto fn = std::move(callbacks.front());
      callbacks.erase(callbacks.begin());
      fn();
    }
  }
  void loop();
  void request_wifi_pause_();
  void request_wifi_resume_();
  void apply_wifi_pause_();
  void apply_wifi_resume_();
};
'''
suffix = r'''
int main() {
  wifi::Radio radio;
  wifi::global_wifi_component = &radio;
  MatterComponent m;
  m.loop();
  assert(!radio.disabled && !m.wifi_paused_);

  // PASE start only schedules work; the radio is changed on the main loop.
  m.request_wifi_pause_();
  m.request_wifi_pause_();
  assert(m.callbacks.size() == 1 && !radio.disabled);
  m.drain();
  assert(radio.disabled && m.wifi_paused_ && radio.disables == 1);
  // An active attempt has no independent 180-second restoration path.
  for (int i = 0; i < 1000000; ++i) m.loop();
  assert(radio.disabled);

  m.request_wifi_resume_(); // Fail-safe with no fabric restores setup access.
  assert(radio.disabled);
  m.drain();
  assert(!radio.disabled && !m.wifi_paused_ && radio.enables == 1);

  // Failure can arrive before the scheduled initial pause is applied.
  m.request_wifi_pause_();
  m.request_wifi_resume_();
  m.drain();
  assert(!radio.disabled && radio.disables == 1);

  // A stale resume from an earlier attempt cannot stop a new PASE session.
  m.request_wifi_pause_();
  m.drain();
  m.request_wifi_resume_();
  m.request_wifi_pause_();
  m.drain();
  assert(radio.disabled && m.wifi_paused_ && radio.enables == 1);

  // Completion or a fabric appearing before a queued resume keeps Wi-Fi off.
  m.request_wifi_resume_();
  m.commissioned_.store(true);
  m.request_wifi_pause_();
  m.drain();
  m.request_wifi_resume_();
  m.drain();
  assert(radio.disabled && radio.enables == 1);

  // A paired reboot disables Wi-Fi without waiting for live appliance UART.
  wifi::Radio boot_radio;
  wifi::global_wifi_component = &boot_radio;
  MatterComponent rebooted;
  rebooted.commissioned_.store(true);
  rebooted.loop();
  assert(boot_radio.disabled && rebooted.wifi_paused_);
  // A delayed Wi-Fi-setting callback cannot leave paired Wi-Fi enabled.
  boot_radio.enable();
  rebooted.loop();
  assert(boot_radio.disabled && boot_radio.disables == 2);
  for (int i = 0; i < 1000000; ++i) rebooted.loop();
  assert(boot_radio.disabled && boot_radio.disables == 2);

  wifi::Radio optional_radio;
  wifi::global_wifi_component = &optional_radio;
  MatterComponent optional;
  optional.pause_wifi_during_commissioning_ = false;
  optional.commissioned_.store(true);
  optional.request_wifi_pause_();
  optional.loop();
  optional.drain();
  assert(!optional_radio.disabled);

  std::cout << "PASS: actual Matter radio policy keeps Wi-Fi off during PASE, "
               "after pairing and after reboot; only failed unpaired attempts "
               "resume, including queued-event races\n";
}
'''
harness = prefix + methods + suffix
print("PASS: commissioning event wiring, stored-profile boot path, and BOOT 10-second factory reset")
if args.emit:
    args.emit.parent.mkdir(parents=True, exist_ok=True)
    args.emit.write_text(harness, encoding="utf-8")
    print(f"Emitted actual-policy C++ harness: {args.emit}")
else:
    compiler = next((path for name in ("g++", "clang++", "c++") if (path := shutil.which(name))), None)
    if not compiler:
        raise SystemExit("No C++ compiler found. Run with --emit PATH and compile the harness on the build host.")
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        cpp = tmp / "wifi_policy.cpp"
        exe = tmp / "wifi_policy_test"
        cpp.write_text(harness, encoding="utf-8")
        subprocess.run([compiler, "-std=c++17", "-Wall", "-Wextra", "-Werror", str(cpp), "-o", str(exe)], check=True)
        subprocess.run([str(exe)], check=True)
