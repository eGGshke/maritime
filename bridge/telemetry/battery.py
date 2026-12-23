#TODO: Need on classes
import foxglove

from gz.msgs10.battery_state_pb2 import BatteryState

from bridge.telemetry import SIM_TIME_FIELD

FOXGLOVE_BATTERY_TOPIC = "/wamv/battery"
BATTERY_LABEL = "Battery:"
SOC_FIELD = "soc_pct"
CHARGE_FIELD = "charge_ah"
CAPACITY_FIELD = "capacity_ah"
VOLTAGE_FIELD = "voltage_v"
CURRENT_FIELD = "current_a"
POWER_FIELD = "power_w"
STATUS_FIELD = "status"

last_battery_ns = None


def on_battery(msg: BatteryState):
    global last_battery_ns

    stamp = msg.header.stamp
    ns = stamp.sec * 1_000_000_000 + stamp.nsec

    if last_battery_ns is not None and 0 <= ns - last_battery_ns < 100_000_000:
        return

    data = {
        SIM_TIME_FIELD: ns / 1e9,
        SOC_FIELD: min(100.0, max(0.0, msg.percentage)),
        CHARGE_FIELD: min(msg.capacity, max(0.0, msg.charge)),
        CAPACITY_FIELD: msg.capacity,
        VOLTAGE_FIELD: msg.voltage,
        CURRENT_FIELD: msg.current,
        POWER_FIELD: msg.current * msg.voltage,
        STATUS_FIELD: BatteryState.PowerSupplyStatus.Name(msg.power_supply_status),
    }

    foxglove.log(FOXGLOVE_BATTERY_TOPIC, data)
    if last_battery_ns is None:
        print(BATTERY_LABEL, data, flush=True)

    last_battery_ns = ns
