"""Read-only WAM-V pose and battery feed from Gazebo Transport to Foxglove."""
import math
import os
import signal
import foxglove
from gz.transport13 import Node
from gz.msgs10.battery_state_pb2 import BatteryState
from gz.msgs10.pose_v_pb2 import Pose_V

TOPIC = "/world/sydney_regatta/dynamic_pose/info"
BATTERY_TOPIC = "/model/wamv/battery/main/state"
last_ns = None
last_battery_ns = None


def on_battery(msg: BatteryState):
    global last_battery_ns
    stamp = msg.header.stamp
    ns = stamp.sec * 1_000_000_000 + stamp.nsec
    if last_battery_ns is not None and 0 <= ns - last_battery_ns < 100_000_000:
        return

    # LinearBatteryPlugin uses percent and positive charging current with
    # fix_issue_225 and invert_current_sign enabled in the WAM-V SDF.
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


def on_pose(msg):
    global last_ns
    stamp = msg.header.stamp
    ns = stamp.sec * 1_000_000_000 + stamp.nsec

    if last_ns is not None and 0 <= ns - last_ns < 100_000_000:
        return

    for model in msg.pose:
        if model.name != "wamv":
            continue

        p, q = model.position, model.orientation
        yaw = math.atan2(2 * (q.w * q.z + q.x * q.y), 1 - 2 * (q.y * q.y + q.z * q.z))
        data = {"sim_s": ns / 1e9, "x_m": p.x, "y_m": p.y, "z_m": p.z,
                "yaw_deg": math.degrees(yaw)}
        foxglove.log("/wamv/pose", data)

        if last_ns is None:
            print("WAM-V:", data, flush=True)

        last_ns = ns

        break


if __name__ == "__main__":
    server = foxglove.start_server(name="Sydney Regatta · WAM-V", host="127.0.0.1",
                                   port=int(os.environ.get("WAMV_PORT", "8766")))
    node = Node()
    node.subscribe(Pose_V, TOPIC, on_pose)
    node.subscribe(BatteryState, BATTERY_TOPIC, on_battery)
    try:
        while True:
            signal.pause()
    except KeyboardInterrupt:
        pass
    finally:
        server.stop()
