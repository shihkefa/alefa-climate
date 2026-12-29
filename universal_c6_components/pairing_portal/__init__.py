import esphome.codegen as cg
import esphome.config_validation as cv
from esphome.components import web_server_base
from esphome.components.matter.types import MatterComponent
from esphome.const import CONF_ID

AUTO_LOAD = ["web_server_base"]
DEPENDENCIES = ["wifi", "matter"]
ns = cg.esphome_ns.namespace("pairing_portal")
PairingPortal = ns.class_("PairingPortal", cg.Component)
CONFIG_SCHEMA = cv.Schema({
    cv.GenerateID(): cv.declare_id(PairingPortal),
    cv.GenerateID(web_server_base.CONF_WEB_SERVER_BASE_ID): cv.use_id(web_server_base.WebServerBase),
    cv.Required("matter_id"): cv.use_id(MatterComponent),
}).extend(cv.COMPONENT_SCHEMA)

def _final_validate(config):
    from esphome.components import socket
    socket.consume_sockets(1, "pairing_portal", socket.SocketType.UDP)(config)
    socket.consume_sockets(4, "pairing_portal")(config)
    socket.consume_sockets(1, "mqtt_bridge")(config)
    socket.consume_sockets(1, "mqtt_time", socket.SocketType.UDP)(config)
    socket.consume_sockets(4, "matter", socket.SocketType.UDP)(config)

FINAL_VALIDATE_SCHEMA = _final_validate

async def to_code(config):
    from esphome.components import wifi
    from esphome.components.esp32 import (
        include_builtin_idf_component, request_tls, require_certificate_bundle,
        add_idf_sdkconfig_option,
    )
    # Runtime broker configuration uses the bundled ESP-IDF 5.5 ESP-MQTT
    # library, independent of ESPHome's compile-time mqtt: integration.
    include_builtin_idf_component("mqtt")
    request_tls()
    require_certificate_bundle()
    add_idf_sdkconfig_option("CONFIG_MBEDTLS_HAVE_TIME_DATE", True)
    add_idf_sdkconfig_option("CONFIG_MQTT_TRANSPORT_SSL", True)
    add_idf_sdkconfig_option("CONFIG_MQTT_PROTOCOL_311", True)
    add_idf_sdkconfig_option("CONFIG_MQTT_TRANSPORT_WEBSOCKET", False)
    wifi.request_wifi_scan_results_lock()
    base = await cg.get_variable(config[web_server_base.CONF_WEB_SERVER_BASE_ID])
    parent = await cg.get_variable(config["matter_id"])
    var = cg.new_Pvariable(config[CONF_ID], base, parent)
    await cg.register_component(var, config)
    cg.add_library("wjtje/qr-code-generator-library", "1.7.0")
