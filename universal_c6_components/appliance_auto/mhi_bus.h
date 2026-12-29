#pragma once
#include "mhi_protocol.h"
namespace esphome::appliance_auto::mhi {
// Single shared appliance port. Only the saved CNS profile may drive SPI.
bool start(bool commissioned);
bool clock_recent(uint32_t now);
bool latest(Sample &s);
void submit(Command c);
void silence();
void passive();
}
