#TODO: Need on classes
import foxglove

from gz.msgs10.battery_state_pb2 import BatteryState
from gz.msgs10.pose_v_pb2 import Pose_V

last_battery_ns = None

def on_battery(msg: BatteryState):
    global last_battery_ns

    stamp = msg.header.stamp
    ns = stamp.sec * 1_000_000_000 + stamp.nsec

    if last_battery_ns is not None and 0 <= ns - last_battery_ns < 100_000_000:
        return

    data = {
        "sim_s": ns / 1e9,
        "soc_pct": min(100.0, max(0.0, msg.percentage)),
        "charge_ah": min(msg.capacity, max(0.0, msg.charge)),
        "capacity_ah": msg.capacity,
        "voltage_v": msg.voltage,
        "current_a": msg.current,
        "power_w": msg.current * msg.voltage,
        "status": BatteryState.PowerSupplyStatus.Name(msg.power_supply_status),
    }

    foxglove.log("/wamv/battery", data)
    if last_battery_ns is None:
        print("Battery:", data, flush=True)

    last_battery_ns = ns
