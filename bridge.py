import os

from gz.msgs10.battery_state_pb2 import BatteryState
from gz.msgs10.pose_v_pb2 import Pose_V
from gz.transport13 import Node

import foxglove
from bridge.simulation.control_service import (
    create_control_service,
    handle_control_request,
)
from bridge.telemetry.battery import on_battery
from bridge.telemetry.pose import on_pose

POSE_TOPIC = "/world/sydney_regatta/dynamic_pose/info"
BATTERY_TOPIC = "/model/wamv/battery/main/state"

if __name__ == "__main__":
    server = foxglove.start_server(
        name="Sydney Regatta · WAM-V",
        host="127.0.0.1",
        port=int(os.environ.get("WAMV_PORT", "8766")),
        capabilities=[foxglove.Capability.Services],
        supported_encodings=["json"],
        services=[create_control_service(handle_control_request)]
    )

    node = Node()

    if node.subscribe(Pose_V, POSE_TOPIC, on_pose) is False:
        raise RuntimeError(f"Failed to subscribe to {POSE_TOPIC}")

    if node.subscribe(BatteryState, BATTERY_TOPIC, on_battery) is False:
        raise RuntimeError(f"Failed to subscribe to {BATTERY_TOPIC}")

    try:
        while True:
            signal.pause()
    except KeyboardInterrupt:
        pass
    finally:
        server.stop()
