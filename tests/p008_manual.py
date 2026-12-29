"""Интерактивный изолированный сеанс P008 без запуска приёмочных проверок."""

import os
import signal
import subprocess
import sys
import tempfile
import time
from contextlib import ExitStack
from pathlib import Path
from threading import Thread

from websockets.exceptions import WebSocketException
from websockets.sync.client import connect

from bridge import P008_TELEMETRY_ENABLED, P008_TELEMETRY_ENV, PORT_ENV, SERVER_HOST
from bridge.network import TELEMETRY_HOST, TELEMETRY_HOST_ENV, TELEMETRY_PORT_ENV
from bridge.recording import DROPPED, ENABLED, RECORD_DIR_ENV, RECORDING_STATE_TOPIC, SCENARIO_ENV, VARIANT_ENV
from tests import DARWIN, GAZEBO_BASE_COMMAND, GAZEBO_COMMAND, PARTITION_ENV, WORLD_ENV
from tests.foxglove_bridge import FoxgloveTestClient, ROOT, stop_process
from tests.p008_buoyancy import GENERATED, make_world
from tools.logstream.server import LogServer
from tools.p008 import (
    LAN_HOST_ENV, LOG_ADDRESS, LOG_PORT, LOG_PORT_ENV, MAX_PORT, NO_RECORDING, OBSERVATION, OBSERVER_PORT,
    OBSERVER_PORT_ENV, PORT_ERROR, PROTOCOL,
)
from tools.p008.listen import verify_observer

RUN_PREFIX = "p008_manual_"
MODEL = "model.sdf"
RECORDINGS = "recordings"
SCENARIO = "p008_manual"
DISABLED_PORT = "0"
SERVER, GUI, BRIDGE = "server.log", "gui.log", "bridge.log"
GUI_COMMAND = ("gz", "sim", "-g", "-v", "3", *GAZEBO_COMMAND[len(GAZEBO_BASE_COMMAND):],
               "--render-engine", "ogre2")
BRIDGE_COMMAND = (sys.executable, "-u", "bridge.py")
WS_URL = "ws://{}:{}"
OPEN_FOXGLOVE = "foxglove://open?ds=foxglove-websocket&ds.url={}"
STARTUP_TIMEOUT_S = 60.0
POLL_S = 0.25
CONNECT_TIMEOUT_S = 0.5
FAILED = "Процесс {} завершился (код {}). Журнал: {}"
TIMEOUT = "Foxglove Bridge не открыл порт за {} с. Журнал: {}"
LOG_PATH = "Журналы P008: {}"
CONNECTION = "Foxglove: {} (раскладка foxglove/WAM-V.json)"
STOP_HINT = "Для остановки закройте окно Gazebo или нажмите Ctrl+C."
STOPPED = "P008 остановлен. Журналы сохранены."


def spawn(stack, command, env, directory, log_name):
    with (directory / log_name).open("wb") as log:
        child = subprocess.Popen(command, cwd=ROOT, env=env, stdin=subprocess.DEVNULL, stdout=log,
                                 stderr=subprocess.STDOUT, start_new_session=True)
    # Учитываем дочерние процессы gz CLI, даже если его оболочка уже завершилась.
    stack.callback(stop_process, child)
    return child


def check_process(child, name, directory):
    if child.poll() is not None:
        raise RuntimeError(FAILED.format(name, child.returncode, directory / name))


def start_network(stack, env, directory, port):
    host = env.get(LAN_HOST_ENV)
    if not host:
        return None
    log_port = int(env.get(LOG_PORT_ENV, LOG_PORT))
    telemetry_port = int(env.get(OBSERVER_PORT_ENV, OBSERVER_PORT))
    ports = {port, log_port, telemetry_port}
    if len(ports) != 3 or min(ports) < 1 or max(ports) > MAX_PORT:
        raise ValueError(PORT_ERROR)
    env.update({TELEMETRY_HOST_ENV: host, TELEMETRY_PORT_ENV: str(telemetry_port)})
    server = stack.enter_context(LogServer((host, log_port), directory))
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    stack.callback(thread.join)
    stack.callback(server.shutdown)
    print(LOG_ADDRESS.format(host, log_port), flush=True)
    return WS_URL.format(SERVER_HOST if host == TELEMETRY_HOST else host, telemetry_port)


def wait_for_bridge(processes, directory, port, observer=None):
    deadline = time.monotonic() + STARTUP_TIMEOUT_S
    while time.monotonic() < deadline:
        for name, child in processes.items():
            check_process(child, name, directory)
        try:
            url = observer or WS_URL.format(SERVER_HOST, port)
            with connect(url, subprotocols=[PROTOCOL], proxy=None, open_timeout=CONNECT_TIMEOUT_S,
                         close_timeout=CONNECT_TIMEOUT_S) as ws:
                if observer:
                    verify_observer(ws, CONNECT_TIMEOUT_S)
                    client = FoxgloveTestClient(ws)
                    client.subscribe(RECORDING_STATE_TOPIC)
                    client.wait_until(lambda: RECORDING_STATE_TOPIC in client.samples, RECORDING_STATE_TOPIC)
                    state = client.samples[RECORDING_STATE_TOPIC]
                    if not state.get(ENABLED) or state[DROPPED]:
                        raise RuntimeError(NO_RECORDING)
                return
        except (OSError, WebSocketException):
            time.sleep(POLL_S)
    raise TimeoutError(TIMEOUT.format(STARTUP_TIMEOUT_S, directory / BRIDGE))


def stop_signal(signum, frame):
    raise KeyboardInterrupt


def main(variant):
    directory = Path(tempfile.mkdtemp(prefix=RUN_PREFIX, dir=GENERATED))
    world = make_world(directory, GENERATED / variant / MODEL)
    port = int(os.environ[PORT_ENV])
    env = dict(os.environ, **{PARTITION_ENV: directory.name, WORLD_ENV: str(world),
                            P008_TELEMETRY_ENV: P008_TELEMETRY_ENABLED, TELEMETRY_PORT_ENV: DISABLED_PORT,
                            RECORD_DIR_ENV: str(directory / RECORDINGS), SCENARIO_ENV: SCENARIO,
                            VARIANT_ENV: variant})
    print(LOG_PATH.format(directory), flush=True)
    signal.signal(signal.SIGTERM, stop_signal)
    try:
        with ExitStack() as stack:
            observer = start_network(stack, env, directory, port)
            server = spawn(stack, (*GAZEBO_COMMAND, str(world)), env, directory, SERVER)
            bridge = spawn(stack, BRIDGE_COMMAND, env, directory, BRIDGE)
            gui = spawn(stack, GUI_COMMAND, env, directory, GUI)
            wait_for_bridge({SERVER: server, BRIDGE: bridge, GUI: gui}, directory, port, observer)
            if observer:
                print(OBSERVATION.format(env[TELEMETRY_HOST_ENV], env[TELEMETRY_PORT_ENV]), flush=True)
            url = WS_URL.format(SERVER_HOST, port)
            print(CONNECTION.format(url), STOP_HINT, sep="\n", flush=True)
            if sys.platform == DARWIN:
                subprocess.run(("open", OPEN_FOXGLOVE.format(url)), check=False)
            while gui.poll() is None:
                check_process(server, SERVER, directory)
                check_process(bridge, BRIDGE, directory)
                time.sleep(POLL_S)
            if gui.returncode != 0:
                check_process(gui, GUI, directory)
    except KeyboardInterrupt:
        return 130
    finally:
        print(STOPPED, flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
