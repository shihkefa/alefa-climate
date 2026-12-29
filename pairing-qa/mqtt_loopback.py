"""One-session MQTT 3.1.1 broker fixture for the AFW01 host harness.

Run with python -B mqtt_loopback.py PATH_TO_HARNESS. The harness receives a
single ephemeral port number. No appliance, remote broker or real account
is involved. This is a deliberately narrow test peer, not a broker service.
"""
import io
import json
from pathlib import Path
import socket
import subprocess
import sys
import time


CLIENT = b"alefa-climate-123456"
ROOT = b"alefa/" + CLIENT + b"/"


def check(ok, message):
    if not ok:
        raise AssertionError(message)


def read(f, count):
    data = f.read(count)
    check(len(data) == count, "Truncated MQTT packet or unexpected EOF")
    return data


def field(f):
    return read(f, int.from_bytes(read(f, 2), "big"))


def packet(f):
    kind = read(f, 1)[0]
    size = 0
    for shift in (0, 7, 14, 21):
        b = read(f, 1)[0]
        size |= (b & 127) << shift
        if b < 128:
            check(size <= 8192, "Oversize client packet")
            return kind, io.BytesIO(read(f, size))
    raise AssertionError("Invalid MQTT remaining length")


def publish(conn, suffix, value, retained=False):
    topic = ROOT + b"set/" + suffix
    data = len(topic).to_bytes(2, "big") + topic + value
    check(len(data) < 128, "Test command exceeds one-byte remaining length")
    conn.sendall(bytes((0x31 if retained else 0x30, len(data))) + data)


def session(conn, stream):
    kind, f = packet(stream)
    check(kind == 0x10 and field(f) == b"MQTT" and read(f, 1) == b"\x04",
          "Expected MQTT 3.1.1 CONNECT")
    flags = read(f, 1)[0]
    check(flags & 0xE7 == 0xE6 and (flags >> 3) & 3 != 3,
          "Expected clean session, username, password and retained will")
    read(f, 2)  # Keepalive
    check(field(f) == CLIENT, "Incorrect client ID")
    check(field(f) == ROOT + b"availability" and field(f) == b"offline", "Incorrect will")
    check(field(f) == b"demo" and field(f) == b"test-value" and not f.read(),
          "Incorrect test credentials or extra CONNECT data")
    conn.sendall(b"\x20\x02\x00\x00")

    kind, f = packet(stream)
    check(kind == 0x82, "Expected SUBSCRIBE")
    mid = read(f, 2)
    check(mid != b"\0\0" and field(f) == ROOT + b"set/#" and f.read() == b"\x01",
          "Expected a single, device-scoped QoS 1 subscription")
    conn.sendall(b"\x90\x03" + mid + b"\x01")
    publish(conn, b"power", b"ON", retained=True)

    def expect(power, result):
        got_availability = got_result = False
        got_state = power is None
        for _ in range(32):
            kind, data = packet(stream)
            if kind == 0xC0 and not data.read():
                conn.sendall(b"\xd0\x00")
                continue
            check(kind >> 4 == 3, "Expected PUBLISH")
            qos, retained = (kind >> 1) & 3, bool(kind & 1)
            check(qos in (0, 1), "Unexpected publish QoS")
            topic = field(data)
            if qos:
                packet_id = read(data, 2)
                check(packet_id != b"\0\0", "Zero PUBLISH packet identifier")
                conn.sendall(b"\x40\x02" + packet_id)
            value = data.read()
            check(b"test-value" not in value, "Credential in publication")
            if topic == ROOT + b"availability":
                check(retained and value == b"online", "Bad online announcement")
                got_availability = True
            elif topic == ROOT + b"result":
                check(not retained, "Command result cannot be retained")
                status = json.loads(value)["status"]
                if result is None:
                    check(status in ("ignored", "retained"), "Retained command executed")
                else:
                    check(not got_result and status == result, "Unexpected command result")
                    got_result = True
            elif topic == ROOT + b"state":
                state = json.loads(value)
                check(retained and state["online"] is True, "Expected retained live state")
                if result is None:
                    check(state["power"] is False, "Retained ON affected initial state")
                elif result == "invalid":
                    check(state["power"] is True and state.get("target") != 31,
                          "Out-of-range target changed state")
                if state["power"] is power:
                    got_state = True
            else:
                raise AssertionError("Publication outside expected device topics")
            if got_state and (got_availability if result is None else got_result):
                return
        raise AssertionError("Too many publications before expected reply")

    expect(False, None)
    publish(conn, b"power", b"ON")
    expect(True, "accepted")
    publish(conn, b"target", b"31")
    expect(None, "invalid")
    publish(conn, b"power", b"OFF")
    expect(False, "accepted")


def run(exe):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as server:
        server.bind(("127.0.0.1", 0))
        server.listen(1)
        server.settimeout(0.2)
        port = server.getsockname()[1]
        child = subprocess.Popen([str(Path(exe).resolve(strict=True)), str(port)])
        try:
            deadline = time.monotonic() + 10
            while True:
                try:
                    conn, peer = server.accept()
                    break
                except socket.timeout:
                    check(child.poll() is None, "Harness exited before connecting")
                    check(time.monotonic() < deadline, "Harness connection timed out")
            with conn:
                check(peer[0] == "127.0.0.1", "Expected loopback client")
                conn.settimeout(8)
                conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                with conn.makefile("rb") as stream:
                    session(conn, stream)
            check(child.wait(timeout=6) == 0, "Harness exited with an error")
        finally:
            if child.poll() is None:
                child.kill()
                child.wait()
    print("PASS MQTT loopback: CONNECT, will, SUBACK, retained state, live ON, target 31 rejected, live OFF")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("Usage: python -B mqtt_loopback.py PATH_TO_HARNESS")
    run(sys.argv[1])
