"""P008.3: изолированная проверка плавучести пробной модели WAM-V."""

import argparse
import json
import math
import os
import socket
import subprocess
import sys
import time
import uuid
from contextlib import ExitStack, contextmanager
from pathlib import Path
from xml.etree.ElementTree import parse

from websockets.sync.client import connect

from bridge import MAIN_MODULE, PORT_ENV, SIM_TIME_FIELD, STATUS_FIELD
from bridge.engine import ACCEPTED, ENGINE_FIELD, ENGINES, SERVICE_NAME as ENGINE_SERVICE, STOP
from bridge.environment import (
    ACTION_FIELD, FACTORS_FIELD, BASELINE_FIELD, HEIGHT_FIELD, OPERATION_ID_FIELD,
    PERIOD_FIELD, DIRECTION_FIELD, RESULT_FIELD, SERVICE_NAME as ENVIRONMENT_SERVICE,
    CONFIRMED, UNVERIFIED, TERMINAL_STATUSES, OBSERVED_FIELD, PHYSICS, RESET,
    SET, STATE_TOPIC, TARGET_FIELD, VALUES_FIELD, WAVES, WAVE_ACK_TOPIC,
    WAVE_CONSUMER, WAVE_GAIN, WAVE_VERSION,
)
from bridge.metrics import ENGINES_FIELD, METRICS_TOPIC, PITCH_FIELD, ROLL_FIELD, VALID_FIELD, Z_FIELD
from bridge.network import TELEMETRY_PORT_ENV
from bridge.recording import RECORD_DISABLE_ENV, DISABLED_VALUE
from bridge.simulation import FRESH_FIELD, PAUSED_FIELD, SIM_STATE_TOPIC
from bridge.telemetry import ACTUAL_FIELD, REQUESTED_FIELD, THRUST_FIELD
from tests import GAZEBO_COMMAND, PARTITION_ENV, WORLD_ENV
from tests.foxglove_bridge import FoxgloveTestClient, PROTOCOL, ROOT, stop_process
from tests.fixtures.p008.check_results import ERROR, NOT_CHECKED as UNTESTED, STATUS, capture, successful, write_results


FIXTURE = ROOT / "tests/fixtures/p008"
GENERATED = FIXTURE / "generated"
PROBE_MODEL = GENERATED / "pnp_true/model.sdf"
SOURCE_WORLD = ROOT / "sim/worlds/sydney_regatta.sdf"
WORLD_COPY = "world.sdf"
MODEL_PATH = "model"
WORLD_PATH = "world"
WAMV_INCLUDE = "include[name='wamv']"
POSE_PATH = "pose"
RUN_PREFIX = "p008_buoyancy_"
RESULT_FILE = "buoyancy.json"
SIMULATION_REPORT = "simulation.json"
SCENE_FILE = "scene_links.json"
SCENE_COMMAND = (sys.executable, "-B", "-m", "tests.p008_scene")
SCENE_TIMEOUT_S = 25.0
EXPECTED_LINKS = {"base_link", "radar_link", "rudder_shaft_link", "pnp_link"}
GAZEBO_CHECK, BUOYANCY_CHECK, ENVIRONMENT_CHECK = "gazebo", "buoyancy", "environment"
MODEL_WAIT = "телеметрия загруженной модели wamv"
LINK_ERROR = "Пробные звенья не обнаружены в сцене Gazebo"
WAVE_WAIT = "новая версия поля у обоих Surface"
OPERATION_WAIT = "завершение операции управления волнами"
WAVE_ERROR = "Поле волн не подтверждено физикой"
UNAVAILABLE = "Изолированный стенд недоступен"
OUTPUT_OPTION = "--output"
MODEL_OPTION = "--model"
SERVER_LOG = "server.log"
BRIDGE_LOG = "bridge.log"
BRIDGE_COMMAND = (sys.executable, "-B", "bridge.py")
HOST = "127.0.0.1"
WS_URL = "ws://{}:{}"
GZ_IP_ENV = "GZ_IP"
HOME_ENV = "HOME"
GAZEBO_HOME = "gazebo-home"
DISABLED_PORT = "0"
TOPICS = (SIM_STATE_TOPIC, STATE_TOPIC, METRICS_TOPIC, WAVE_ACK_TOPIC)
CALM = {HEIGHT_FIELD: 0.0, PERIOD_FIELD: 5.0, DIRECTION_FIELD: 0.0}
WAVING = {HEIGHT_FIELD: 1.0, PERIOD_FIELD: 5.0, DIRECTION_FIELD: 90.0}
DURATION_S = 30.0
SETTLE_S = 3.0
STARTUP_TIMEOUT_S = 60.0
MEASUREMENT_TIMEOUT_S = 180.0
CONNECT_RETRY_S = 0.1
MAX_POSE_GAP_S = 0.5
MAX_ACK_GAP_S = 1.0
MAX_ABS_Z_M = 0.5
MAX_TILT_DEG = 30.0
ZERO_TOLERANCE = 1e-6
NO_MODEL = "Сначала сгенерируйте {}"
MODEL_ERROR = "Не найдена модель wamv в шаблоне мира или пробном SDF"
STARTUP_ERROR = "Gazebo или мост завершился до подключения"
STARTUP_TIMEOUT = "Не удалось подключиться к изолированному мосту"
CHANNELS_WAIT = "каналы состояния, позы и подтверждений Surface"
SIMULATION_WAIT = "свежее состояние запущенной симуляции"
BASELINE_WAIT = "исходное поле волн"
CALM_WAIT = "подтверждение нулевого поля обоими Surface"
STOP_WAIT = "оба двигателя остановлены, тяга нулевая"
SETTLE_WAIT = "установившееся положение катера"
INTERVAL_WAIT = "30 секунд симуляции"
POSE_ERROR = "Некорректная поза, пропуск или откат симуляционного времени"
HEIGHT_ERROR = "Высота катера за пределами пробного диапазона"
TILT_ERROR = "Крен или дифферент за пределами пробного диапазона"
ENGINE_ERROR = "Двигатель не остановлен или отсутствуют свежие данные"
ACK_ERROR = "Пропуск, смена версии или ненулевое поле Surface"
STATUS_KEY = "status"
ERROR_KEY = "error"
HISTORY_KEY = "telemetry"
RESULT_KEY = "measurement"
PASSED = "passed"
FAILED = "failed"
NOT_CHECKED = "not_checked"
START_KEY, END_KEY, DURATION_KEY = "start_s", "end_s", "duration_s"
VERSION_KEY, ACKS_KEY = "wave_version", "surface_acks"
MIN_Z_KEY, MAX_Z_KEY = "min_z_m", "max_z_m"
MAX_ROLL_KEY, MAX_PITCH_KEY = "max_abs_roll_deg", "max_abs_pitch_deg"


class ProbeClient(FoxgloveTestClient):
    def __init__(self, ws, environment):
        super().__init__(ws)
        self.environment = environment
        self.history = {topic: [] for topic in TOPICS}

    def receive(self, timeout):
        previous = self.versions.copy()
        super().receive(timeout)
        for topic in TOPICS:
            if self.versions.get(topic) != previous.get(topic):
                self.history[topic].append(self.samples[topic])

    def wait_until(self, predicate, description, timeout=STARTUP_TIMEOUT_S):
        try:
            super().wait_until(predicate, description, timeout)
        except AssertionError as error:
            raise TimeoutError(str(error)) from error


def make_world(directory, model_path):
    if not model_path.is_file():
        raise FileNotFoundError(NO_MODEL.format(model_path))
    tree = parse(SOURCE_WORLD)
    world = tree.find(WORLD_PATH)
    original = world.find(WAMV_INCLUDE) if world is not None else None
    model = parse(model_path).find(MODEL_PATH)
    if original is None or model is None or original.find(POSE_PATH) is None:
        raise ValueError(MODEL_ERROR)
    model.insert(0, original.find(POSE_PATH))
    index = list(world).index(original)
    world.remove(original)
    world.insert(index, model)
    path = directory / WORLD_COPY
    tree.write(path, encoding="utf-8", xml_declaration=True)
    return path


@contextmanager
def probe_stand(directory, model_path=PROBE_MODEL):
    world = make_world(directory, model_path)
    with socket.socket() as sock:
        sock.bind((HOST, 0))
        port = sock.getsockname()[1]
    home = directory / GAZEBO_HOME
    home.mkdir()
    env = dict(os.environ, **{PARTITION_ENV: directory.name, WORLD_ENV: str(world), PORT_ENV: str(port),
                             GZ_IP_ENV: HOST, TELEMETRY_PORT_ENV: DISABLED_PORT,
                             RECORD_DISABLE_ENV: DISABLED_VALUE, HOME_ENV: str(home)})
    with ExitStack() as stack:
        def spawn(command, log_name):
            log = stack.enter_context((directory / log_name).open("wb"))
            child = subprocess.Popen(command, cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT,
                                     start_new_session=True)
            stack.callback(stop_process, child)
            return child

        server = spawn((*GAZEBO_COMMAND, str(world)), SERVER_LOG)
        bridge = spawn(BRIDGE_COMMAND, BRIDGE_LOG)
        deadline = time.monotonic() + STARTUP_TIMEOUT_S
        while time.monotonic() < deadline:
            if server.poll() is not None or bridge.poll() is not None:
                raise RuntimeError(STARTUP_ERROR)
            try:
                ws = stack.enter_context(connect(WS_URL.format(HOST, port), proxy=None, subprotocols=[PROTOCOL],
                                                 open_timeout=2, close_timeout=1))
                break
            except ConnectionRefusedError:
                time.sleep(CONNECT_RETRY_S)
        else:
            raise TimeoutError(STARTUP_TIMEOUT)
        yield ProbeClient(ws, env)


def stopped(sample):
    engines = sample.get(ENGINES_FIELD, {})
    return all((row := engines.get(engine, {})).get(FRESH_FIELD) is True
               and row.get(REQUESTED_FIELD) is False and row.get(ACTUAL_FIELD) is False
               and row.get(THRUST_FIELD) is not None and abs(row[THRUST_FIELD]) <= ZERO_TOLERANCE
               for engine in ENGINES)


def calm_ack(ack, operation_id, version):
    return (ack.get(OPERATION_ID_FIELD) == operation_id and ack.get(WAVE_VERSION) == version
            and ack.get(HEIGHT_FIELD) == CALM[HEIGHT_FIELD] and ack.get(WAVE_GAIN) == 0.0)


def latest_acks(client):
    return {ack[WAVE_CONSUMER]: ack for ack in client.history[WAVE_ACK_TOPIC]
            if ack.get(WAVE_CONSUMER) in ENGINES}


def wave_matches(actual, expected):
    return isinstance(actual, dict) and all(actual.get(key) is not None
                                            and math.isclose(actual[key], value, rel_tol=0, abs_tol=ZERO_TOLERANCE)
                                            for key, value in expected.items())


def confirmed_wave(client, operation_id, previous, expected):
    acks = latest_acks(client)
    if set(acks) != set(ENGINES):
        return False
    version = acks[ENGINES[0]].get(WAVE_VERSION)
    return (isinstance(version, int) and version > previous and all(
        ack.get(WAVE_VERSION) == version and ack.get(OPERATION_ID_FIELD) == operation_id and wave_matches(ack, expected)
        for ack in acks.values()))


def prepare(client):
    client.wait_until(lambda: all(topic in client.channels for topic in TOPICS), CHANNELS_WAIT, STARTUP_TIMEOUT_S)
    client.subscribe(*TOPICS)
    client.wait_until(lambda: (state := client.samples.get(SIM_STATE_TOPIC, {})).get(FRESH_FIELD) is True
                      and state.get(PAUSED_FIELD) is False, SIMULATION_WAIT, STARTUP_TIMEOUT_S)
    client.wait_until(lambda: bool(client.samples.get(STATE_TOPIC, {}).get(FACTORS_FIELD, {})
                                   .get(WAVES, {}).get(BASELINE_FIELD)), BASELINE_WAIT, STARTUP_TIMEOUT_S)


def wave_factor(client):
    return client.samples.get(STATE_TOPIC, {}).get(FACTORS_FIELD, {}).get(WAVES, {})


def apply_waves(client, action, values=None):
    expected = values if values is not None else wave_factor(client)[BASELINE_FIELD]
    previous = max((ack[WAVE_VERSION] for ack in latest_acks(client).values()), default=0)
    request = {TARGET_FIELD: WAVES, ACTION_FIELD: action}
    if values is not None:
        request[VALUES_FIELD] = values
    reply = client.wait_reply(client.send_call(ENVIRONMENT_SERVICE, request))
    assert reply[RESULT_FIELD] == ACCEPTED, reply
    operation_id = reply[OPERATION_ID_FIELD]
    client.wait_until(lambda: confirmed_wave(client, operation_id, previous, expected), WAVE_WAIT, STARTUP_TIMEOUT_S)
    client.wait_until(lambda: wave_factor(client).get(OPERATION_ID_FIELD) == operation_id
                      and wave_factor(client).get(STATUS_FIELD) in TERMINAL_STATUSES, OPERATION_WAIT, STARTUP_TIMEOUT_S)
    factor = wave_factor(client)
    assert factor[STATUS_FIELD] in (CONFIRMED, UNVERIFIED), (WAVE_ERROR, factor)
    assert wave_matches(factor[OBSERVED_FIELD][PHYSICS], expected), (WAVE_ERROR, factor)
    return latest_acks(client)


def check_gazebo(client, directory):
    client.wait_until(lambda: SIM_STATE_TOPIC in client.channels and METRICS_TOPIC in client.channels,
                      MODEL_WAIT, STARTUP_TIMEOUT_S)
    client.subscribe(SIM_STATE_TOPIC, METRICS_TOPIC)
    client.wait_until(lambda: client.samples.get(SIM_STATE_TOPIC, {}).get(FRESH_FIELD) is True
                      and client.samples.get(METRICS_TOPIC, {}).get(VALID_FIELD) is True, MODEL_WAIT, STARTUP_TIMEOUT_S)
    path = directory / SCENE_FILE
    subprocess.run((*SCENE_COMMAND, str(path)), cwd=ROOT, env=client.environment, timeout=SCENE_TIMEOUT_S, check=True)
    links = json.loads(path.read_text())
    assert EXPECTED_LINKS <= set(links), (LINK_ERROR, links)
    return links


def measure(client):
    prepare(client)
    for engine in ENGINES:
        reply = client.wait_reply(client.send_call(ENGINE_SERVICE, {ENGINE_FIELD: engine, ACTION_FIELD: STOP}))
        assert reply[RESULT_FIELD] == ACCEPTED, reply
    client.wait_until(lambda: stopped(client.samples.get(METRICS_TOPIC, {})), STOP_WAIT, STARTUP_TIMEOUT_S)

    acks = apply_waves(client, SET, CALM)
    operation_id = acks[ENGINES[0]][OPERATION_ID_FIELD]
    version = acks[ENGINES[0]][WAVE_VERSION]
    settle_until = client.samples[METRICS_TOPIC][SIM_TIME_FIELD] + SETTLE_S
    client.wait_until(lambda: (pose := client.samples[METRICS_TOPIC])[SIM_TIME_FIELD] >= settle_until
                      and pose[VALID_FIELD] and stopped(pose), SETTLE_WAIT, STARTUP_TIMEOUT_S)

    first = len(client.history[METRICS_TOPIC]) - 1
    start = client.history[METRICS_TOPIC][first][SIM_TIME_FIELD]
    client.wait_until(lambda: client.samples[METRICS_TOPIC][SIM_TIME_FIELD] >= start + DURATION_S,
                      INTERVAL_WAIT, MEASUREMENT_TIMEOUT_S)
    poses = client.history[METRICS_TOPIC][first:]
    end = poses[-1][SIM_TIME_FIELD]
    times = [pose[SIM_TIME_FIELD] for pose in poses]
    assert end - start >= DURATION_S and all(0 < b - a <= MAX_POSE_GAP_S for a, b in zip(times, times[1:])), POSE_ERROR
    for pose in poses:
        assert pose[VALID_FIELD] and all(math.isfinite(pose[key]) for key in (Z_FIELD, ROLL_FIELD, PITCH_FIELD)), POSE_ERROR
        assert abs(pose[Z_FIELD]) <= MAX_ABS_Z_M, (HEIGHT_ERROR, pose)
        assert max(abs(pose[ROLL_FIELD]), abs(pose[PITCH_FIELD])) <= MAX_TILT_DEG, (TILT_ERROR, pose)
        assert stopped(pose), (ENGINE_ERROR, pose)

    counts = {}
    for engine in ENGINES:
        acks = [ack for ack in client.history[WAVE_ACK_TOPIC] if ack.get(WAVE_CONSUMER) == engine
                and ack.get(SIM_TIME_FIELD) is not None and start <= ack[SIM_TIME_FIELD] <= end]
        stamps = [start, *(ack[SIM_TIME_FIELD] for ack in acks), end]
        assert acks and all(calm_ack(ack, operation_id, version) for ack in acks), (ACK_ERROR, engine, acks)
        assert all(0 <= b - a <= MAX_ACK_GAP_S for a, b in zip(stamps, stamps[1:])), (ACK_ERROR, engine, stamps)
        counts[engine] = len(acks)
    return {START_KEY: start, END_KEY: end, DURATION_KEY: end - start, VERSION_KEY: version, ACKS_KEY: counts,
            MIN_Z_KEY: min(p[Z_FIELD] for p in poses), MAX_Z_KEY: max(p[Z_FIELD] for p in poses),
            MAX_ROLL_KEY: max(abs(p[ROLL_FIELD]) for p in poses), MAX_PITCH_KEY: max(abs(p[PITCH_FIELD]) for p in poses)}


def check_environment(client):
    prepare(client)
    baseline = wave_factor(client)[BASELINE_FIELD]
    waves = apply_waves(client, SET, WAVING)
    reset = apply_waves(client, RESET)
    return {BASELINE_FIELD: baseline, SET: waves, RESET: reset}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(OUTPUT_OPTION, type=Path, default=GENERATED / (RUN_PREFIX + uuid.uuid4().hex))
    parser.add_argument(MODEL_OPTION, type=Path, default=PROBE_MODEL)
    args = parser.parse_args()
    directory = args.output.resolve()
    directory.mkdir(parents=True, exist_ok=True)
    checks = {name: {STATUS: UNTESTED, ERROR: UNAVAILABLE} for name in (GAZEBO_CHECK, BUOYANCY_CHECK, ENVIRONMENT_CHECK)}
    client = None
    try:
        with probe_stand(directory, args.model.resolve()) as client:
            capture(checks, GAZEBO_CHECK, lambda: check_gazebo(client, directory))
            capture(checks, BUOYANCY_CHECK, lambda: measure(client))
            capture(checks, ENVIRONMENT_CHECK, lambda: check_environment(client))
    except Exception as error:
        for row in checks.values():
            if row.get(ERROR) == UNAVAILABLE:
                row[ERROR] = str(error)
    finally:
        result = {**checks[BUOYANCY_CHECK], HISTORY_KEY: client.history if client is not None else {}}
        write_results(directory / RESULT_FILE, result)
        write_results(directory / SIMULATION_REPORT, checks)
        print(directory / SIMULATION_REPORT)
    return successful(checks)


if __name__ == MAIN_MODULE:
    sys.exit(0 if main() else 1)
