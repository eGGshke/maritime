from bridge import NS_PER_SECOND

SERVICE_NAME = "/wamv/engine/control"
SERVICE_TYPE = "EngineControl"
REQUEST_TYPE = "EngineRequest"
RESPONSE_TYPE = "EngineReply"

SCHEMA_ENCODING = "jsonschema"

ENGINE_FIELD = "engine"
ACTION_FIELD = "action"
RESULT_FIELD = "result"

LEFT = "left"
RIGHT = "right"
START = "start"
STOP = "stop"

ACCEPTED = "accepted"
INVALID = "invalid"
BUSY = "busy"
STALE = "stale"
REJECTED = "rejected"
UNKNOWN = "unknown"

ENGINES = (LEFT, RIGHT)
ACTIONS = (START, STOP)
RESULTS = (
    ACCEPTED, INVALID, BUSY, STALE, REJECTED, UNKNOWN,
)

REQUEST_SCHEMA = {
    "type": "object",
    "properties": {
        ENGINE_FIELD: {"type": "string", "enum": ENGINES},
        ACTION_FIELD: {"type": "string", "enum": ACTIONS},
    },
    "required": [ENGINE_FIELD, ACTION_FIELD],
    "additionalProperties": False,
}

RESPONSE_SCHEMA = {
    "type": "object",
    "properties": {
        RESULT_FIELD: {"type": "string", "enum": RESULTS},
    },
    "required": [RESULT_FIELD],
    "additionalProperties": False,
}

CONTROL_TOPICS = {
    LEFT: "/model/wamv/engine/left/control",
    RIGHT: "/model/wamv/engine/right/control",
}

HEARTBEAT_TOPICS = {
    LEFT: "/model/wamv/engine/left/heartbeat",
    RIGHT: "/model/wamv/engine/right/heartbeat",
}

HEARTBEAT_INTERVAL_S = 0.05
REQUEST_TIMEOUT_MS = 1000

TRANSPORT_RESULTS = (ACCEPTED, REJECTED, BUSY)

ADVERTISE_ERROR = "Cannot advertise heartbeat: {}"
CONTROL_ERROR = "Engine control failed: %s, start=%s"
UNKNOWN_RESULT = "Unknown engine control result: %s"
HEARTBEAT_ERROR = "Engine heartbeat failed: %s"

STOPPED = "stopped"
STARTING = "starting"
RUNNING = "running"
STOPPING = "stopping"
FAULT = "fault"

ZERO_SPEED_RAD_S = 0.1
VELOCITY_FRESH_LIMIT_NS = NS_PER_SECOND // 2
TRANSITION_LIMIT_NS = NS_PER_SECOND

SPAWN_METHOD = "spawn"
IPC_TIMEOUT_S = 2.0
WORKER_JOIN_TIMEOUT_S = 2.0

IPC_ERROR = "Engine worker communication failed: %s"
