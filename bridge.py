import os
import signal

from gz.msgs10.battery_state_pb2 import BatteryState
from gz.msgs10.pose_v_pb2 import Pose_V
from gz.transport13 import Node

import foxglove
from bridge.simulation.control_service import (
    JSON_ENCODING,
    create_control_service,
    handle_control_request,
)
from bridge.telemetry.battery import on_battery
from bridge.telemetry.pose import on_pose

MAIN_MODULE = "__main__"
SERVER_NAME = "Sydney Regatta · WAM-V"
SERVER_HOST = "127.0.0.1"
PORT_ENV = "WAMV_PORT"
DEFAULT_PORT = 8766

POSE_TOPIC = "/world/sydney_regatta/dynamic_pose/info"
BATTERY_TOPIC = "/model/wamv/battery/main/state"
SUBSCRIPTION_ERROR = "Failed to subscribe to {topic}"


if __name__ == MAIN_MODULE:
    server = foxglove.start_server(
        name=SERVER_NAME,
        host=SERVER_HOST,
        port=int(os.environ.get(PORT_ENV, DEFAULT_PORT)),
        capabilities=[foxglove.Capability.Services],
        supported_encodings=[JSON_ENCODING],
        services=[create_control_service(handle_control_request)]
    )

    node = Node()

    if node.subscribe(Pose_V, POSE_TOPIC, on_pose) is False:
        raise RuntimeError(SUBSCRIPTION_ERROR.format(topic=POSE_TOPIC))

    if node.subscribe(BatteryState, BATTERY_TOPIC, on_battery) is False:
        raise RuntimeError(SUBSCRIPTION_ERROR.format(topic=BATTERY_TOPIC))

    try:
        while True:
            signal.pause()
    except KeyboardInterrupt:
        pass
    finally:
        server.stop()
