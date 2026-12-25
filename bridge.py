import os
import time
from functools import partial
from uuid import uuid4

import logging
from xml.etree.ElementTree import ParseError

from bridge.config import WORLD_ENV, WORLD_CONFIG_PATH
from bridge.config.environment import load_wind_baseline
from bridge.environment import WIND, WIND_SETUP_ERROR
from bridge.environment.wind import WindAdapter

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
    WORLD_STATS_TOPIC
)
from bridge.config.environment import load_environment_limits
from bridge.engine.control_service import create_engine_control_service
from bridge.engine.controller import EngineController
from bridge.engine.transport import EngineTransport
from bridge.environment.control_service import create_environment_control_service
from bridge.environment.controller import EnvironmentController
from bridge.environment.state import EnvironmentState
from bridge.environment.telemetry import EnvironmentTelemetry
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
    environment_limits = load_environment_limits()
    session_id = str(uuid4())
    environment_state = EnvironmentState(session_id)

    adapters = {}

    try:
        adapters[WIND] = WindAdapter(node)

        world_path = os.environ.get(WORLD_ENV, WORLD_CONFIG_PATH)
        wind_baseline = load_wind_baseline(world_path)

        environment_state.set_baseline(WIND, wind_baseline)

    except (OSError, ParseError, ValueError, RuntimeError):
        logging.getLogger(__name__).exception(WIND_SETUP_ERROR)

    environment_controller = EnvironmentController(session_id, state, environment_state, adapters=adapters)


    transport = EngineTransport(node)
    controller = EngineController(transport, state)
    server = None
    environment_telemetry = None

    try:
        engine_telemetry = EngineTelemetry(controller)
        engine_telemetry.subscribe(node)

        state_channel = foxglove.Channel(SIM_STATE_TOPIC, schema=STATE_SCHEMA)
        environment_telemetry = EnvironmentTelemetry(environment_controller)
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
            services=[
                create_control_service(handle_control_request),
                create_engine_control_service(controller.command),
                create_environment_control_service(
                    environment_controller.command, limits=environment_limits
                ),
            ],
        )

        while True:
            started = time.monotonic()

            state_channel.log(state.snapshot())
            engine_telemetry.publish()

            environment_controller.tick()
            environment_telemetry.publish()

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
            try:
                environment_controller.close()

                if environment_telemetry is not None:
                    environment_telemetry.publish_events()
            finally:
                transport.close()
