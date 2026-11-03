// Per-board commissioning identity record; no SDK dependency, no shared PIN.
#pragma once
#include <array>
#include <cstddef>
#include <cstdint>
#include <cstring>

namespace esphome::matter::identity {
constexpr size_t SALT_SIZE = 32;
constexpr size_t VERIFIER_SIZE = 97;
constexpr size_t RECORD_SIZE = 157;
using Record = std::array<uint8_t, RECORD_SIZE>;
struct Data {
  std::array<uint8_t, 6> mac{};
  uint16_t discriminator{0};
  uint32_t passcode{0};
  uint32_t iterations{1000};
  std::array<uint8_t, SALT_SIZE> salt{};
  std::array<uint8_t, VERIFIER_SIZE> verifier{};
};
inline bool valid_passcode(uint32_t pin) {
  if (pin == 0 || pin > 99999998) return false;
  for (uint32_t invalid : {11111111u, 22222222u, 33333333u, 44444444u,
                           55555555u, 66666666u, 77777777u, 88888888u,
                           99999999u, 12345678u, 87654321u})
    if (pin == invalid) return false;
  return true;
}
inline uint32_t crc32(const uint8_t *bytes, size_t size) {
  uint32_t crc = 0xffffffffu;
  for (size_t i = 0; i < size; ++i) {
    crc ^= bytes[i];
    for (int bit = 0; bit < 8; ++bit)
      crc = (crc >> 1) ^ ((crc & 1) ? 0xedb88320u : 0);
  }
  return ~crc;
}
inline void put32(uint8_t *p, uint32_t n) {
  for (int i = 0; i < 4; ++i) p[i] = uint8_t(n >> (8 * i));
}
inline uint32_t get32(const uint8_t *p) {
  uint32_t n = 0;
  for (int i = 0; i < 4; ++i) n |= uint32_t(p[i]) << (8 * i);
  return n;
}
inline bool valid(const Data &d) {
  return valid_passcode(d.passcode) && d.discriminator <= 4095 &&
         d.iterations >= 1000 && d.iterations <= 100000;
}
inline Record encode(const Data &d) {
  Record r{};
  const uint8_t magic[8] = {'A','L','E','F','A','I','D',1};
  std::memcpy(r.data(), magic, sizeof(magic));
  std::memcpy(r.data() + 8, d.mac.data(), d.mac.size());
  r[14] = uint8_t(d.discriminator);
  r[15] = uint8_t(d.discriminator >> 8);
  put32(r.data() + 16, d.passcode);
  put32(r.data() + 20, d.iterations);
  std::memcpy(r.data() + 24, d.salt.data(), d.salt.size());
  std::memcpy(r.data() + 56, d.verifier.data(), d.verifier.size());
  put32(r.data() + 153, crc32(r.data(), 153));
  return r;
}
inline bool decode(const Record &r, const std::array<uint8_t, 6> &mac, Data &out) {
  const uint8_t magic[8] = {'A','L','E','F','A','I','D',1};
  if (std::memcmp(r.data(), magic, sizeof(magic)) != 0 ||
      std::memcmp(r.data() + 8, mac.data(), mac.size()) != 0 ||
      get32(r.data() + 153) != crc32(r.data(), 153)) return false;
  Data d;
  d.mac = mac;
  d.discriminator = uint16_t(r[14]) | (uint16_t(r[15]) << 8);
  d.passcode = get32(r.data() + 16);
  d.iterations = get32(r.data() + 20);
  std::memcpy(d.salt.data(), r.data() + 24, d.salt.size());
  std::memcpy(d.verifier.data(), r.data() + 56, d.verifier.size());
  if (!valid(d)) return false;
  out = d;
  return true;
}
}  // namespace esphome::matter::identity
