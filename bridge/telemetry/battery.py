#TODO: Need on classes
import foxglove
from bridge.recording.session import record_event

from gz.msgs10.battery_state_pb2 import BatteryState

from bridge.telemetry import (
    BATTERY_LABEL,
    CAPACITY_FIELD,
    CHARGE_FIELD,
    CURRENT_FIELD,
    FOXGLOVE_BATTERY_TOPIC,
    NS_PER_SECOND,
    POWER_FIELD,
    PUBLISH_INTERVAL_NS,
    SIM_TIME_FIELD,
    SOC_FIELD,
    STATUS_FIELD,
    VOLTAGE_FIELD,
)

last_battery_ns = None


def on_battery(msg: BatteryState):
    global last_battery_ns

    stamp = msg.header.stamp
    ns = stamp.sec * NS_PER_SECOND + stamp.nsec

    if last_battery_ns is not None and 0 <= ns - last_battery_ns < PUBLISH_INTERVAL_NS:
        return

    data = {
        SIM_TIME_FIELD: ns / NS_PER_SECOND,
        SOC_FIELD: min(100.0, max(0.0, msg.percentage)),
        CHARGE_FIELD: min(msg.capacity, max(0.0, msg.charge)),
        CAPACITY_FIELD: msg.capacity,
        VOLTAGE_FIELD: msg.voltage,
        CURRENT_FIELD: msg.current,
        POWER_FIELD: msg.current * msg.voltage,
        STATUS_FIELD: BatteryState.PowerSupplyStatus.Name(msg.power_supply_status),
    }

    foxglove.log(FOXGLOVE_BATTERY_TOPIC, data)
    record_event(FOXGLOVE_BATTERY_TOPIC, data)
    if last_battery_ns is None:
        print(BATTERY_LABEL, data, flush=True)

    last_battery_ns = ns
