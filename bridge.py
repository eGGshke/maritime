import os
import signal

from gz.msgs10.battery_state_pb2 import BatteryState
from gz.msgs10.pose_v_pb2 import Pose_V
from gz.transport13 import Node

import foxglove
from bridge import (
    BATTERY_TOPIC,
    DEFAULT_PORT,
    JSON_ENCODING,
    MAIN_MODULE,
    PORT_ENV,
    POSE_TOPIC,
    SERVER_HOST,
    SERVER_NAME,
    SUBSCRIPTION_ERROR,
)
from bridge.simulation.control_service import (
    create_control_service,
    handle_control_request,
)
from bridge.telemetry.battery import on_battery
from bridge.telemetry.pose import on_pose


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
