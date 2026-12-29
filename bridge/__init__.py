MAIN_MODULE = "__main__"
SERVER_NAME = "Sydney Regatta · WAM-V"
SERVER_HOST = "127.0.0.1"
PORT_ENV = "WAMV_PORT"
DEFAULT_PORT = 8766

P008_TELEMETRY_ENV = "WAMV_P008_TELEMETRY"
P008_TELEMETRY_ENABLED = "1"

POSE_TOPIC = "/world/sydney_regatta/dynamic_pose/info"
BATTERY_TOPIC = "/model/wamv/battery/main/state"
WORLD_STATS_TOPIC = "/world/sydney_regatta/stats"
SUBSCRIPTION_ERROR = "Failed to subscribe to {topic}"

JSON_ENCODING = "json"
NS_PER_SECOND = 1_000_000_000
SIM_TIME_FIELD = "sim_s"
STATUS_FIELD = "status"
