"""Build and run the real MQTT bridge with a simulated SDK on loopback."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

from mqtt_loopback import run


HERE = Path(__file__).resolve().parent
PORTAL = HERE.parent / "universal_c6_components" / "pairing_portal"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiler", default=os.environ.get("CXX", "g++"))
    args = parser.parse_args()
    compiler = shutil.which(args.compiler)
    if not compiler:
        parser.error("Pass the host g++ path with --compiler")
    # MinGW needs companion tools and runtime DLLs on the executable path.
    os.environ["PATH"] = str(Path(compiler).resolve().parent) + os.pathsep + os.environ["PATH"]
    with tempfile.TemporaryDirectory(prefix="afw01-mqtt-") as directory:
        temp = Path(directory)
        # Production mqtt_bridge.cpp is included unchanged. The host runner
        # supplies the SDK declarations in place of the target-only headers.
        for name in ("esphome/core/helpers.h", "esphome/core/defines.h", "esphome/core/hal.h",
                     "esphome/components/appliance_auto/appliance_auto.h", "mqtt_client.h",
                     "esp_crt_bundle.h", "esp_netif_sntp.h", "nvs.h"):
            header = temp / name
            header.parent.mkdir(parents=True, exist_ok=True)
            header.touch()
        exe = temp / ("mqtt_check.exe" if os.name == "nt" else "mqtt_check")
        cmd = [compiler, "-std=c++17", "-O1", "-I", str(temp), "-I", str(PORTAL),
               str(HERE / "mqtt_transport_check.cpp"), "-o", str(exe)]
        if os.name == "nt":
            cmd.append("-lws2_32")
        subprocess.run(cmd, check=True)
        run(exe)


if __name__ == "__main__":
    main()
