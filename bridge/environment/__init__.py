SERVICE_NAME = "/sim/environment/control"
SERVICE_TYPE = "EnvironmentControl"
REQUEST_TYPE = "EnvironmentRequest"
RESPONSE_TYPE = "EnvironmentReply"

SCHEMA_ENCODING = "jsonschema"

STATE_TOPIC = "/sim/environment/state"
EVENTS_TOPIC = "/sim/environment/events"

TARGET_FIELD = "target"
ACTION_FIELD = "action"
VALUES_FIELD = "values"

RESULT_FIELD = "result"
OPERATION_ID_FIELD = "operation_id"
REASON_FIELD = "reason"

WIND = "wind"
CURRENT = "current"
WAVES = "waves"
LIGHT = "light"

SET = "set"
RESET = "reset"

TARGETS = (WIND, CURRENT, WAVES, LIGHT)
ACTIONS = (SET, RESET)

ACCEPTED = "accepted"
INVALID = "invalid"
STALE = "stale"
PAUSED = "paused"
BUSY = "busy"
UNSUPPORTED = "unsupported"
REJECTED = "rejected"

RESULTS = (
    ACCEPTED, INVALID, STALE, PAUSED,
    BUSY, UNSUPPORTED, REJECTED,
)

EAST_FIELD = "east_mps"
NORTH_FIELD = "north_mps"
HEIGHT_FIELD = "height_m"
PERIOD_FIELD = "period_s"
DIRECTION_FIELD = "direction_deg"
DIFFUSE_FIELD = "diffuse_scale"

WIND_MAX_MPS = 40.0
CURRENT_MAX_MPS = 5.0

HEIGHT_MIN_M = 0.0
HEIGHT_MAX_M = 5.0

PERIOD_MIN_S = 2.0
PERIOD_MAX_S = 20.0

DIRECTION_MIN_DEG = 0.0
DIRECTION_MAX_DEG = 360.0

DIFFUSE_MIN = 0.0
DIFFUSE_MAX = 1.0

VECTOR_FIELDS = (EAST_FIELD, NORTH_FIELD)

VECTOR_LIMITS = {
    WIND: WIND_MAX_MPS,
    CURRENT: CURRENT_MAX_MPS,
}

VALUE_PROPERTIES = {
    **{
        target: {
            field: {
                "type": "number",
                "minimum": -limit,
                "maximum": limit,
            }
            for field in VECTOR_FIELDS
        }
        for target, limit in VECTOR_LIMITS.items()
    },
    WAVES: {
        HEIGHT_FIELD: {
            "type": "number",
            "minimum": HEIGHT_MIN_M,
            "maximum": HEIGHT_MAX_M,
        },
        PERIOD_FIELD: {
            "type": "number",
            "minimum": PERIOD_MIN_S,
            "maximum": PERIOD_MAX_S,
        },
        DIRECTION_FIELD: {
            "type": "number",
            "minimum": DIRECTION_MIN_DEG,
            "exclusiveMaximum": DIRECTION_MAX_DEG,
        },
    },
    LIGHT: {
        DIFFUSE_FIELD: {
            "type": "number",
            "minimum": DIFFUSE_MIN,
            "maximum": DIFFUSE_MAX,
        },
    },
}

VALUE_SCHEMAS = {
    target: {
        "type": "object",
        "properties": properties,
        "required": tuple(properties),
        "additionalProperties": False,
    }
    for target, properties in VALUE_PROPERTIES.items()
}

REQUEST_SCHEMA = {
    "type": "object",
    "properties": {
        TARGET_FIELD: {"type": "string", "enum": TARGETS},
        ACTION_FIELD: {"type": "string", "enum": ACTIONS},
        VALUES_FIELD: {"type": "object"},
    },
    "required": [TARGET_FIELD, ACTION_FIELD],
    "additionalProperties": False,
    "oneOf": [
        {
            "properties": {
                ACTION_FIELD: {"const": RESET},
            },
            "not": {"required": [VALUES_FIELD]},
        },
        *[
            {
                "properties": {
                    TARGET_FIELD: {"const": target},
                    ACTION_FIELD: {"const": SET},
                    VALUES_FIELD: schema,
                },
                "required": [VALUES_FIELD],
            }
            for target, schema in VALUE_SCHEMAS.items()
        ],
    ],
}

RESPONSE_SCHEMA = {
    "type": "object",
    "properties": {
        RESULT_FIELD: {"type": "string", "enum": RESULTS},
        OPERATION_ID_FIELD: {"type": ["string", "null"]},
        REASON_FIELD: {"type": ["string", "null"]},
    },
    "required": [
        RESULT_FIELD,
        OPERATION_ID_FIELD,
        REASON_FIELD,
    ],
    "additionalProperties": False,
}
