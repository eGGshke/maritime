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