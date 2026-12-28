import os
import sys
from pathlib import Path
from xml.etree.ElementTree import parse

MAIN_MODULE = "__main__"

LEFT, RIGHT = 0, 1
OFF = 0.0
WAMV_MODEL = Path(__file__).resolve().parents[1] / "sim/models/wam-v/model.sdf"
DRIVE_PLUGIN = 'model/plugin[@name="maritime::WamvDrive"]'
ENGINE_THRUST_FIELDS = ("left_thrust_n", "right_thrust_n")


def configured_thrusts():
    plugin = parse(WAMV_MODEL).find(DRIVE_PLUGIN)
    return tuple(float(plugin.findtext(field)) for field in ENGINE_THRUST_FIELDS)

ACCEPTED = "accepted"
REJECTED = "rejected"

PARTITION_ENV = "GZ_PARTITION"
PARTITION_PREFIX = "drive_test_"
WORLD_ENV = "WORLD"

WORLD_CONTROL = "/world/sydney_regatta/control"
WORLD_STATS = "/world/sydney_regatta/stats"

CONTROL_TOPICS = (
    "/model/wamv/engine/left/control",
    "/model/wamv/engine/right/control",
)

HEARTBEAT_TOPICS = (
    "/model/wamv/engine/left/heartbeat",
    "/model/wamv/engine/right/heartbeat",
)

THRUST_TOPICS = (
    "/model/wamv/joint/left_engine_propeller_joint/cmd_thrust",
    "/model/wamv/joint/right_engine_propeller_joint/cmd_thrust",
)

RENDER_BACKEND_ENV = "MARITIME_RENDER_BACKEND"
DARWIN = "darwin"
METAL = "metal"
OPENGL = "opengl"
FORCE_VERSION = "--force-version"
RENDER_BACKEND_FLAG = "--render-engine-api-backend"
SIM_VERSIONS = {DARWIN: "8", "linux": "10"}
TRANSPORT_VERSIONS = {DARWIN: "13", "linux": "15"}
GAZEBO_BASE_COMMAND = ("gz", "sim", "-s", "-r", "-v", "2")


def gazebo_command(platform, backend=None):
    return (*GAZEBO_BASE_COMMAND, FORCE_VERSION, SIM_VERSIONS[platform],
            RENDER_BACKEND_FLAG, backend or (METAL if platform == DARWIN else OPENGL))


GAZEBO_COMMAND = gazebo_command(sys.platform, os.environ.get(RENDER_BACKEND_ENV))
GZ_TRANSPORT_VERSION = TRANSPORT_VERSIONS[sys.platform]

HEARTBEAT_INTERVAL = 0.05
POLL_INTERVAL = 0.02
STABLE_INTERVAL = 0.4
STARTUP_TIMEOUT = 20
STATE_TIMEOUT = 3
WATCHDOG_TIMEOUT = 1.5
REQUEST_TIMEOUT_MS = 1000

TIMEOUT_ERROR = "Не получено ожидаемое состояние"
HEARTBEAT_ERROR = "Ошибка публикации heartbeat"
