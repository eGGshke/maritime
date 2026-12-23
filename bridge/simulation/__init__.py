from bridge import JSON_ENCODING, NS_PER_SECOND, SIM_TIME_FIELD, STATUS_FIELD

NS_PER_MS = 1_000_000

FRESH_LIMIT_NS = NS_PER_SECOND

WAITING = "waiting"
FRESH_FIELD = "fresh"
PAUSED_FIELD = "paused"
ITERATIONS_FIELD = "iterations"
AGE_FIELD = "age_ms"
STABLE_PAUSE_FIELD = "stable_pause"

SCHEMA_ENCODING = "jsonschema"
SCHEMA_TYPE = "type"
SCHEMA_PROPERTIES = "properties"
SCHEMA_ENUM = "enum"
SCHEMA_REQUIRED = "required"
SCHEMA_ADDITIONAL_PROPERTIES = "additionalProperties"
OBJECT_TYPE = "object"
STRING_TYPE = "string"

SERVICE_NAME = "/sim/control"
SERVICE_TYPE = "SimControl"
REQUEST_TYPE = "SimRequest"
RESPONSE_TYPE = "SimReply"
ACTION_FIELD = "action"
RESULT_FIELD = "result"

PING = "ping"
PONG = "pong"
INVALID = "invalid"
ACTIONS = (PING, "pause", "step_125", "play")
RESULTS = (
    PONG, INVALID, "stale", "busy", "pause_required", "accepted", "rejected", "unknown",
)
