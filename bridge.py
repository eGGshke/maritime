import os
import time
from functools import partial

from gz.msgs10.battery_state_pb2 import BatteryState
from gz.msgs10.pose_v_pb2 import Pose_V
from gz.msgs10.world_stats_pb2 import WorldStatistics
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
    WORLD_STATS_TOPIC,
)
from bridge.engine.control_service import create_engine_control_service
from bridge.engine.controller import EngineController
from bridge.engine.listener import EngineListener
from bridge.engine.transport import EngineTransport
from bridge.simulation import SIM_STATE_TOPIC, STATE_PUBLISH_INTERVAL_S, STATE_SCHEMA
from bridge.simulation.control_service import create_control_service, handle_control_request
from bridge.simulation.state import SimulationState
from bridge.simulation.stats import on_stats
from bridge.telemetry.battery import on_battery
from bridge.telemetry.engine import EngineTelemetry
from bridge.telemetry.pose import on_pose

if __name__ == MAIN_MODULE:
    node = Node()
    state = SimulationState()
    transport = EngineTransport(node)
    controller = EngineController(transport, state)
    listener = EngineListener(controller)
    server = None

    try:
        engine_telemetry = EngineTelemetry(controller)
        engine_telemetry.subscribe(node)

        state_channel = foxglove.Channel(SIM_STATE_TOPIC, schema=STATE_SCHEMA)
        for message_type, topic, callback in (
                (Pose_V, POSE_TOPIC, on_pose),
                (BatteryState, BATTERY_TOPIC, on_battery),
                (WorldStatistics, WORLD_STATS_TOPIC, partial(on_stats, state=state)),
        ):
            if not node.subscribe(message_type, topic, callback):
                raise RuntimeError(SUBSCRIPTION_ERROR.format(topic=topic))

        controller.start_workers()

        server = foxglove.start_server(
            name=SERVER_NAME,
            host=SERVER_HOST,
            port=int(os.environ.get(PORT_ENV, DEFAULT_PORT)),
            capabilities=[foxglove.Capability.Services],
            supported_encodings=[JSON_ENCODING],
            server_listener=listener,
            services=[
                create_control_service(handle_control_request),
                create_engine_control_service(controller.command),
            ],
        )

        while True:
            started = time.monotonic()

            state_channel.log(state.snapshot())
            engine_telemetry.publish()

            elapsed = time.monotonic() - started
            time.sleep(max(0, STATE_PUBLISH_INTERVAL_S - elapsed))

    except KeyboardInterrupt:
        pass

    finally:
        try:
            try:
                if server is not None:
                    server.stop()
            finally:
                controller.close()
        finally:
            transport.close()
