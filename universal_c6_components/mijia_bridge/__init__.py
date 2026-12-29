import esphome.codegen as cg
import esphome.config_validation as cv
from esphome.components import uart, text_sensor, binary_sensor
from esphome.components.appliance_auto import ApplianceAuto
from esphome.const import CONF_ID

DEPENDENCIES = ["uart", "appliance_auto"]
ns = cg.esphome_ns.namespace("mijia_bridge")
MijiaBridge = ns.class_("MijiaBridge", cg.Component, uart.UARTDevice)

CONFIG_SCHEMA = cv.Schema({
    cv.GenerateID(): cv.declare_id(MijiaBridge),
    cv.Required("appliance_id"): cv.use_id(ApplianceAuto),
    cv.Optional("address", default=1): cv.int_range(min=1, max=16),
    cv.Optional("poll_interval", default="1s"): cv.All(cv.positive_time_period_milliseconds, cv.Range(min=cv.TimePeriod(milliseconds=100), max=cv.TimePeriod(seconds=10))),
    cv.Optional("dehumidifier_power_only", default=True): cv.boolean,
    cv.Optional("dehumidifier_fan_control", default=False): cv.boolean,
    cv.Optional("status"): text_sensor.text_sensor_schema(),
    cv.Optional("recent_response"): binary_sensor.binary_sensor_schema(),
}).extend(cv.COMPONENT_SCHEMA).extend(uart.UART_DEVICE_SCHEMA)

FINAL_VALIDATE_SCHEMA = uart.final_validate_device_schema(
    "mijia_bridge", baud_rate=115200, require_tx=True, require_rx=True,
    data_bits=8, parity="NONE", stop_bits=1,
)

async def to_code(config):
    var = cg.new_Pvariable(config[CONF_ID])
    await cg.register_component(var, config)
    await uart.register_uart_device(var, config)
    cg.add(var.set_appliance(await cg.get_variable(config["appliance_id"])))
    cg.add(var.set_address(config["address"]))
    cg.add(var.set_poll_interval(config["poll_interval"]))
    cg.add(var.set_dehumidifier_power_only(config["dehumidifier_power_only"]))
    cg.add(var.set_dehumidifier_fan_control(config["dehumidifier_fan_control"]))
    if "status" in config:
        cg.add(var.set_status_sensor(await text_sensor.new_text_sensor(config["status"])))
    if "recent_response" in config:
        cg.add(var.set_connected_sensor(await binary_sensor.new_binary_sensor(config["recent_response"])))
