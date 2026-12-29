import os
import signal
import time
from functools import partial
from uuid import uuid4

import logging
from xml.etree.ElementTree import ParseError

from bridge.config import WORLD_ENV, WORLD_CONFIG_PATH
from bridge.environment import (WIND, WIND_SETUP_ERROR, WAVES, WAVE_SETUP_ERROR, LIGHT,
                                LIGHT_SETUP_ERROR, DIFFUSE_FIELD, LIGHT_SCALE_BASELINE)
from bridge.environment.waves import WavesAdapter
from bridge.environment.light import LightAdapter, load_light_baseline
from bridge.environment.wind import WindAdapter

from bridge.gazebo import BatteryState, Pose_V, WorldStatistics, Node

from bridge.config.environment import load_current_baseline
from bridge.environment import CURRENT, CURRENT_SETUP_ERROR
from bridge.environment.current import CurrentAdapter

import foxglove
from bridge import (
    BATTERY_TOPIC,
    DEFAULT_PORT,
    JSON_ENCODING,
    MAIN_MODULE,
    P008_TELEMETRY_ENV,
    P008_TELEMETRY_ENABLED,
    PORT_ENV,
    POSE_TOPIC,
    SERVER_HOST,
    SERVER_NAME,
    SUBSCRIPTION_ERROR,
    WORLD_STATS_TOPIC
)
from bridge.config.environment import load_environment_limits, load_wind_baseline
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
from bridge.metrics import METRICS_SCHEMA, METRICS_TOPIC
from bridge.metrics.environment import EnvironmentMetrics
from bridge.visualization.schema import display_schema
from bridge.network.telemetry import start_telemetry_server
from bridge.recording import RECORDING_STATE_TOPIC, ENABLED
from bridge.recording.session import start_recording, record_event


def stop_signal(signum, frame):
    raise KeyboardInterrupt

if __name__ == MAIN_MODULE:
    node = Node()
    state = SimulationState()
    environment_limits = load_environment_limits()
    session_id = str(uuid4())
    environment_state = EnvironmentState(session_id)
    signal.signal(signal.SIGTERM, stop_signal)
    recording = start_recording(session_id)

    adapters = {}

    try:
        adapters[WIND] = WindAdapter(node)

        world_path = os.environ.get(WORLD_ENV, WORLD_CONFIG_PATH)
        wind_baseline = load_wind_baseline(world_path)

        environment_state.set_baseline(WIND, wind_baseline)

    except (OSError, ParseError, ValueError, RuntimeError):
        logging.getLogger(__name__).exception(WIND_SETUP_ERROR)

    try:
        adapters[CURRENT] = CurrentAdapter(node)
        current_baseline = load_current_baseline()
        environment_state.set_baseline(CURRENT, current_baseline)

    except (OSError, ParseError, ValueError, RuntimeError):
        logging.getLogger(__name__).exception(CURRENT_SETUP_ERROR)

    try:
        adapters[WAVES] = WavesAdapter(node, environment_state)
    except (OSError, RuntimeError):
        logging.getLogger(__name__).exception(WAVE_SETUP_ERROR)

    try:
        light_baseline = load_light_baseline(os.environ.get(WORLD_ENV, WORLD_CONFIG_PATH))
        adapters[LIGHT] = LightAdapter(light_baseline)
        environment_state.set_baseline(LIGHT, {DIFFUSE_FIELD: LIGHT_SCALE_BASELINE})
    except (OSError, ParseError, ValueError, RuntimeError):
        logging.getLogger(__name__).exception(LIGHT_SETUP_ERROR)

    environment_controller = EnvironmentController(session_id, state, environment_state, adapters=adapters)


    transport = EngineTransport(node)
    controller = EngineController(transport, state)
    server = None
    telemetry_server = None
    environment_telemetry = None
    p008_telemetry = None

    try:
        engine_telemetry = EngineTelemetry(controller)
        engine_telemetry.subscribe(node)
        metrics = EnvironmentMetrics(engine_state=engine_telemetry.snapshot)
        metrics_channel = foxglove.Channel(METRICS_TOPIC, schema=display_schema(METRICS_SCHEMA))

        state_channel = foxglove.Channel(SIM_STATE_TOPIC, schema=STATE_SCHEMA)
        environment_telemetry = EnvironmentTelemetry(environment_controller)
        if os.environ.get(P008_TELEMETRY_ENV) == P008_TELEMETRY_ENABLED:
            from tests.p008_live import P008Telemetry
            p008_telemetry = P008Telemetry()
        for message_type, topic, callback in (
                (Pose_V, POSE_TOPIC, partial(on_pose, metrics=metrics, metrics_channel=metrics_channel)),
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
                create_engine_control_service(controller.command, world_snapshot=state.snapshot),
                create_environment_control_service(
                    environment_controller.command, limits=environment_limits
                ),
            ],
        )
        telemetry_server = start_telemetry_server()

        while True:
            started = time.monotonic()

            snapshot = state.snapshot()
            if recording is not None:
                recording.world(snapshot)
            state_channel.log(snapshot)
            record_event(SIM_STATE_TOPIC, snapshot)
            foxglove.log(RECORDING_STATE_TOPIC, recording.state() if recording else {ENABLED: False})
            engine_telemetry.publish()

            environment_controller.tick()
            environment_telemetry.publish()
            if p008_telemetry is not None:
                p008_telemetry.publish(snapshot)

            elapsed = time.monotonic() - started
            time.sleep(max(0, STATE_PUBLISH_INTERVAL_S - elapsed))

    except KeyboardInterrupt:
        pass

    finally:
        try:
            try:
                try:
                    try:
                        if p008_telemetry is not None:
                            p008_telemetry.close()
                    finally:
                        if telemetry_server is not None:
                            telemetry_server.stop()
                finally:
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
                try:
                    transport.close()
                finally:
                    if recording is not None:
                        recording.close()
