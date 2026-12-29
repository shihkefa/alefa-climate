// Test-only MQTT 3.1.1 framing for mqtt_loopback.py. No production SDK
// dependencies. Include at global scope after declaring fixture_connack(),
// fixture_suback() and fixture_message(topic, value, retained).
#pragma once
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <string>
#ifdef _WIN32
#ifndef WIN32_LEAN_AND_MEAN
#define WIN32_LEAN_AND_MEAN
#endif
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <winsock2.h>
#include <ws2tcpip.h>
#else
#include <arpa/inet.h>
#include <netinet/tcp.h>
#include <sys/select.h>
#include <sys/socket.h>
#include <unistd.h>
#endif

namespace afw01_fixture {
#ifdef _WIN32
inline SOCKET peer = INVALID_SOCKET;
#else
inline int peer = -1;
#endif
inline std::string input;
inline uint16_t next_id{}, sub_id{};
inline void require(bool ok, const char *why) {
  if (!ok) {
    std::fprintf(stderr, "MQTT loopback fixture: %s\n", why);
    std::exit(2);
  }
}
inline std::string word(uint16_t n) { return {char(n >> 8), char(n & 255)}; }
inline uint16_t get_word(const std::string &s) {
  require(s.size() >= 2, "short field");
  return uint16_t((uint8_t(s[0]) << 8) | uint8_t(s[1]));
}
inline std::string field(const std::string &s) {
  require(s.size() <= 65535, "oversize field");
  return word(uint16_t(s.size())) + s;
}
inline uint16_t identifier() {
  if (++next_id == 0) ++next_id;
  return next_id;
}
inline void send_packet(uint8_t type, const std::string &body) {
  require(body.size() <= 8192, "oversize packet");
  std::string encoded(1, char(type));
  size_t left = body.size();
  do {
    unsigned digit = left & 127;
    left >>= 7;
    encoded += char(digit | (left ? 128 : 0));
  } while (left);
  encoded += body;
  for (size_t i = 0; i < encoded.size();) {
    const auto n = ::send(peer, encoded.data() + i, int(encoded.size() - i), 0);
    require(n > 0, "send failed");
    i += size_t(n);
  }
}

// A single TCP read may contain half a packet, one packet, or several.
// Remove only the first complete packet before dispatching callbacks.
inline bool dispatch_one() {
  if (input.size() < 2) return false;
  const uint8_t type = uint8_t(input[0]);
  size_t size = 0, offset = 1;
  for (unsigned shift = 0;; shift += 7) {
    require(shift <= 21, "invalid remaining length");
    if (offset >= input.size()) return false;
    const uint8_t digit = uint8_t(input[offset++]);
    size |= size_t(digit & 127) << shift;
    if (!(digit & 128)) break;
  }
  require(size <= 8192, "oversize server packet");
  if (input.size() < offset + size) return false;
  const auto body = input.substr(offset, size);
  input.erase(0, offset + size);
  if (type == 0x20) {
    require(body == word(0), "bad CONNACK");
    fixture_connack();
  } else if (type == 0x90) {
    require(body.size() == 3 && sub_id && get_word(body) == sub_id &&
            uint8_t(body[2]) <= 1, "bad SUBACK");
    sub_id = 0;
    fixture_suback();
  } else if (type == 0x40) {
    require(body.size() == 2 && get_word(body), "bad PUBACK");
  } else if ((type >> 4) == 3) {
    const unsigned qos = (type >> 1) & 3;
    const size_t topic_len = get_word(body);
    const size_t data_at = 2 + topic_len + (qos ? 2 : 0);
    require(qos <= 1 && topic_len && body.size() >= data_at, "bad PUBLISH");
    fixture_message(body.substr(2, topic_len), body.substr(data_at), bool(type & 1));
    if (qos) send_packet(0x40, body.substr(data_at - 2, 2));
  } else {
    require(false, "unexpected server packet");
  }
  return true;
}
}  // namespace afw01_fixture

inline void fixture_open(uint16_t port) {
  using namespace afw01_fixture;
  require(port != 0, "expected an ephemeral port");
  input.clear();
  sub_id = next_id = 0;
#ifdef _WIN32
  WSADATA data{};
  require(WSAStartup(MAKEWORD(2, 2), &data) == 0, "WSAStartup failed");
#endif
  peer = ::socket(AF_INET, SOCK_STREAM, IPPROTO_TCP);
#ifdef _WIN32
  require(peer != INVALID_SOCKET, "socket creation failed");
#else
  require(peer >= 0 && peer < FD_SETSIZE, "socket creation failed");
#endif
  sockaddr_in addr{};
  addr.sin_family = AF_INET;
  addr.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
  addr.sin_port = htons(port);
  require(::connect(peer, reinterpret_cast<sockaddr *>(&addr), sizeof(addr)) == 0,
          "loopback connect failed");
  int on = 1;
  ::setsockopt(peer, IPPROTO_TCP, TCP_NODELAY, reinterpret_cast<const char *>(&on), sizeof(on));
}

inline void fixture_connect(const std::string &client, const std::string &username,
                            const std::string &password, const std::string &will_topic,
                            const std::string &will_message) {
  using namespace afw01_fixture;
  // Clean session, retained QoS 1 will and the fixture's test credentials.
  send_packet(0x10, field("MQTT") + char(4) + char(0xee) + word(30) +
              field(client) + field(will_topic) + field(will_message) +
              field(username) + field(password));
}

inline void fixture_subscribe(const std::string &topic, int qos) {
  using namespace afw01_fixture;
  require(qos == 1 && !sub_id, "unexpected subscription");
  sub_id = identifier();
  send_packet(0x82, word(sub_id) + field(topic) + char(qos));
}

inline void fixture_publish(const std::string &topic, const std::string &data,
                            int qos, int retain) {
  using namespace afw01_fixture;
  require((qos == 0 || qos == 1) && (retain == 0 || retain == 1), "bad publish flags");
  send_packet(uint8_t(0x30 | (qos << 1) | retain),
              field(topic) + (qos ? word(identifier()) : std::string{}) + data);
}

inline bool fixture_poll() {
  using namespace afw01_fixture;
  if (dispatch_one()) return true;
  fd_set reads;
  FD_ZERO(&reads);
  FD_SET(peer, &reads);
  timeval wait{0, 10000};
#ifdef _WIN32
  const int nfd = 0;
#else
  const int nfd = peer + 1;
#endif
  const int ready = ::select(nfd, &reads, nullptr, nullptr, &wait);
  require(ready >= 0, "select failed");
  if (!ready) return true;
  char bytes[1024];
  const auto received = ::recv(peer, bytes, sizeof(bytes), 0);
  require(received >= 0, "recv failed");
  if (!received) {
    require(input.empty(), "server closed during packet");
#ifdef _WIN32
    ::closesocket(peer);
    WSACleanup();
#else
    ::close(peer);
#endif
    return false;
  }
  input.append(bytes, size_t(received));
  dispatch_one();
  return true;
}
