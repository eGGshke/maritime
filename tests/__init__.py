MAIN_MODULE = "__main__"

LEFT, RIGHT = 0, 1
ON, OFF = 40, 0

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

GAZEBO_COMMAND = (
    "gz", "sim", "-s", "-r", "-v", "2",
    "--render-engine-api-backend", "metal",
)

HEARTBEAT_INTERVAL = 0.05
POLL_INTERVAL = 0.02
STABLE_INTERVAL = 0.4
STARTUP_TIMEOUT = 20
STATE_TIMEOUT = 3
WATCHDOG_TIMEOUT = 1.5
REQUEST_TIMEOUT_MS = 1000

TIMEOUT_ERROR = "Не получено ожидаемое состояние"
HEARTBEAT_ERROR = "Ошибка публикации heartbeat"