from bridge import NS_PER_SECOND, SIM_TIME_FIELD, STATUS_FIELD
from bridge.simulation import AGE_FIELD, FRESH_FIELD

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

DIRECTION_MIN_DEG = 0.0
DIRECTION_MAX_DEG = 360.0

VECTOR_FIELDS = (EAST_FIELD, NORTH_FIELD)
VECTOR_TARGETS = (WIND, CURRENT)

TYPE_KEY = "type"
PROPERTIES_KEY = "properties"
REQUIRED_KEY = "required"
CONST_KEY = "const"
EXTRA_FIELDS_KEY = "additionalProperties"
ONE_OF_KEY = "oneOf"

NUMBER_TYPE = "number"
OBJECT_TYPE = "object"

REQUEST_SCHEMA_BASE = {
    "type": "object",
    "properties": {
        TARGET_FIELD: {"type": "string", "enum": TARGETS},
        ACTION_FIELD: {"type": "string", "enum": ACTIONS},
        VALUES_FIELD: {"type": "object"},
    },
    "required": [TARGET_FIELD, ACTION_FIELD],
    "additionalProperties": False,
}

RESET_SCHEMA = {
    "properties": {
        ACTION_FIELD: {"const": RESET},
    },
    "not": {"required": [VALUES_FIELD]},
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

# Foxglove reads the result directly from JSON; nullable details stay in the wire response.
FOXGLOVE_RESPONSE_SCHEMA = {
    TYPE_KEY: OBJECT_TYPE,
    PROPERTIES_KEY: {
        RESULT_FIELD: RESPONSE_SCHEMA[PROPERTIES_KEY][RESULT_FIELD],
    },
    REQUIRED_KEY: [RESULT_FIELD],
    EXTRA_FIELDS_KEY: True,
}

MINIMUM_KEY = "minimum"
MAXIMUM_KEY = "maximum"
EXCLUSIVE_MAXIMUM_KEY = "exclusiveMaximum"

INVALID_ENCODING = "invalid_encoding"
INVALID_JSON = "invalid_json"
INVALID_FIELDS = "invalid_fields"
INVALID_TARGET = "invalid_target"
INVALID_ACTION = "invalid_action"
INVALID_VALUES = "invalid_values"
NOT_IMPLEMENTED = "not_implemented"

RESET_FIELDS = frozenset((TARGET_FIELD, ACTION_FIELD))
SET_FIELDS = frozenset((TARGET_FIELD, ACTION_FIELD, VALUES_FIELD))

def number_range(minimum, maximum, *, exclusive=False):
    maximum_key = EXCLUSIVE_MAXIMUM_KEY if exclusive else MAXIMUM_KEY

    return {
        TYPE_KEY: NUMBER_TYPE,
        MINIMUM_KEY: minimum,
        maximum_key: maximum,
    }


def build_value_properties(limits):
    return {
        WIND: {
            field: number_range(-limits.wind_max_mps, limits.wind_max_mps)
            for field in VECTOR_FIELDS
        },
        CURRENT: {
            field: number_range(-limits.current_max_mps, limits.current_max_mps)
            for field in VECTOR_FIELDS
        },
        WAVES: {
            HEIGHT_FIELD: number_range(limits.height_min_m, limits.height_max_m),
            PERIOD_FIELD: number_range(limits.period_min_s, limits.period_max_s),
            DIRECTION_FIELD: number_range(
                DIRECTION_MIN_DEG, DIRECTION_MAX_DEG, exclusive=True
            ),
        },
        LIGHT: {
            DIFFUSE_FIELD: number_range(limits.diffuse_min, limits.diffuse_max),
        },
    }

def build_request_schema(value_properties):
    return {
        **REQUEST_SCHEMA_BASE,
        ONE_OF_KEY: [
            RESET_SCHEMA,
            *[
                {
                    PROPERTIES_KEY: {
                        TARGET_FIELD: {CONST_KEY: target},
                        ACTION_FIELD: {CONST_KEY: SET},
                        VALUES_FIELD: {
                            TYPE_KEY: OBJECT_TYPE,
                            PROPERTIES_KEY: properties,
                            REQUIRED_KEY: tuple(properties),
                            EXTRA_FIELDS_KEY: False,
                        },
                    },
                    REQUIRED_KEY: [VALUES_FIELD],
                }
                for target, properties in value_properties.items()
            ],
        ],
    }

def build_foxglove_request_schema(value_properties):
    # Both vectors share the same fields; advertise their union, validate the selected target in bridge.
    properties = {
        field: number_range(
            min(value_properties[target][field][MINIMUM_KEY] for target in VECTOR_TARGETS),
            max(value_properties[target][field][MAXIMUM_KEY] for target in VECTOR_TARGETS),
        )
        for field in VECTOR_FIELDS
    }
    properties.update(value_properties[WAVES])
    properties.update(value_properties[LIGHT])
    return {
        **REQUEST_SCHEMA_BASE,
        PROPERTIES_KEY: {
            **REQUEST_SCHEMA_BASE[PROPERTIES_KEY],
            VALUES_FIELD: {
                TYPE_KEY: OBJECT_TYPE,
                PROPERTIES_KEY: properties,
                EXTRA_FIELDS_KEY: False,
            },
        },
    }


SESSION_ID_FIELD = "session_id"
FACTORS_FIELD = "factors"
BASELINE_FIELD = "baseline"
REQUESTED_FIELD = "requested"
OBSERVED_FIELD = "observed"
SOURCE_FIELD = "source"
OBSERVATION_REASON_FIELD = "observation_reason"

IDLE = "idle"
PENDING = "pending"
CONFIRMED = "confirmed"
UNVERIFIED = "unverified"
FAILED = "failed"
UNKNOWN = "unknown"

TERMINAL_STATUSES = (CONFIRMED, UNVERIFIED, FAILED, UNKNOWN)

PRIMARY = "primary"
PHYSICS = "physics"
VISUAL = "visual"

NOT_OBSERVED = "not_observed"
OBSERVATION_INCOMPLETE = "observation_incomplete"
INVALID_STATUS = "invalid_status"
INVALID_CHANNEL = "invalid_channel"

TARGET_FIELDS = {
    WIND: VECTOR_FIELDS,
    CURRENT: VECTOR_FIELDS,
    WAVES: (HEIGHT_FIELD, PERIOD_FIELD, DIRECTION_FIELD),
    LIGHT: (DIFFUSE_FIELD,),
}

OBSERVATION_CHANNELS = {
    WIND: (PRIMARY,),
    CURRENT: (PRIMARY,),
    WAVES: (PHYSICS, VISUAL),
    LIGHT: (PRIMARY,),
}


OPERATION_TIMEOUT_NS = 3 * NS_PER_SECOND

CLIENT_ID_FIELD = "client_id"
RECEIVED_MS_FIELD = "received_ms"
LATENCY_MS_FIELD = "latency_ms"

WORLD_STALE = "world_stale"
WORLD_PAUSED = "world_paused"
OPERATION_BUSY = "operation_busy"
OPERATION_TIMEOUT = "operation_timeout"
BASELINE_UNKNOWN = "baseline_unknown"
NO_ADAPTER = "no_adapter"
CANCEL_FAILED = "cancel_failed"
CONTROLLER_CLOSED = "controller_closed"
MISSING_CONFIRMATION = "missing_confirmation"


STATE_PUBLISH_RATE_HZ = 5
STATE_PUBLISH_INTERVAL_NS = NS_PER_SECOND // STATE_PUBLISH_RATE_HZ

STATE_STATUSES = (IDLE, PENDING, *TERMINAL_STATUSES)
EVENT_RESULTS = (*RESULTS, *TERMINAL_STATUSES)

FACTOR_VALUE_SCHEMAS = {
    target: {
        "type": ["object", "null"],
        "properties": {
            name: {"type": "number"} for name in fields
        },
        "required": fields,
        "additionalProperties": False,
    }
    for target, fields in TARGET_FIELDS.items()
}

FACTOR_OBSERVED_SCHEMAS = {
    target: {
        "type": ["object", "null"],
        "properties": {
            name: {"type": ["number", "null"]} for name in fields
        },
        "required": fields,
        "additionalProperties": False,
    }
    for target, fields in TARGET_FIELDS.items()
}

OBSERVATION_PROPERTIES = {
    target: {
        OBSERVED_FIELD: FACTOR_OBSERVED_SCHEMAS[target],
        SOURCE_FIELD: {"type": ["string", "null"]},
        AGE_FIELD: {"type": ["integer", "null"], "minimum": 0},
        OBSERVATION_REASON_FIELD: {"type": ["string", "null"]},
    }
    for target in TARGETS
}

WAVE_OBSERVATION_PROPERTIES = {
    name: {
        "type": "object",
        "properties": {
            channel: schema
            for channel in OBSERVATION_CHANNELS[WAVES]
        },
        "required": OBSERVATION_CHANNELS[WAVES],
        "additionalProperties": False,
    }
    for name, schema in OBSERVATION_PROPERTIES[WAVES].items()
}

FACTOR_STATE_SCHEMAS = {
    target: {
        "type": "object",
        "properties": {
            BASELINE_FIELD: FACTOR_VALUE_SCHEMAS[target],
            REQUESTED_FIELD: FACTOR_VALUE_SCHEMAS[target],
            OPERATION_ID_FIELD: {"type": ["string", "null"]},
            STATUS_FIELD: {"type": "string", "enum": STATE_STATUSES},
            REASON_FIELD: {"type": ["string", "null"]},
            **(
                WAVE_OBSERVATION_PROPERTIES
                if target == WAVES else OBSERVATION_PROPERTIES[target]
            ),
        },
    }
    for target in TARGETS
}

STATE_SCHEMA = {
    "title": "EnvironmentState",
    "type": "object",
    "properties": {
        SESSION_ID_FIELD: {"type": "string"},
        SIM_TIME_FIELD: {"type": ["number", "null"]},
        FRESH_FIELD: {"type": "boolean"},
        FACTORS_FIELD: {
            "type": "object",
            "properties": FACTOR_STATE_SCHEMAS,
            "required": TARGETS,
        },
    },
}

EVENTS_SCHEMA = {
    "title": "EnvironmentEvent",
    "type": "object",
    "properties": {
        SESSION_ID_FIELD: {"type": "string"},
        OPERATION_ID_FIELD: {"type": ["string", "null"]},
        CLIENT_ID_FIELD: {"type": "integer"},
        TARGET_FIELD: {"type": "string", "enum": TARGETS},
        ACTION_FIELD: {"type": "string", "enum": ACTIONS},
        VALUES_FIELD: {
            "type": ["object", "null"],
            "properties": {
                name: {"type": "number"}
                for fields in TARGET_FIELDS.values()
                for name in fields
            },
            "additionalProperties": False,
        },
        RESULT_FIELD: {"type": "string", "enum": EVENT_RESULTS},
        REASON_FIELD: {"type": ["string", "null"]},
        SIM_TIME_FIELD: {"type": ["number", "null"]},
        RECEIVED_MS_FIELD: {"type": "integer"},
        LATENCY_MS_FIELD: {"type": "integer"},
    },
}

ADAPTER_ERROR_LOG = "Environment adapter failed: %s, operation=%s"

WIND_CONTROL_TOPIC = "/world/sydney_regatta/wind"
WIND_VERTICAL_MPS = 0.0
WIND_NO_SUBSCRIBERS = "wind_no_subscribers"
WIND_PUBLISH_FAILED = "wind_publish_failed"
WIND_READBACK_UNAVAILABLE = "wind_readback_unavailable"

CURRENT_CONTROL_TOPIC = "/ocean_current"
CURRENT_VERTICAL_MPS = 0.0

CURRENT_NO_SUBSCRIBERS = "current_no_subscribers"
CURRENT_PUBLISH_FAILED = "current_publish_failed"
CURRENT_READBACK_UNAVAILABLE = "current_readback_unavailable"

CURRENT_ADVERTISE_ERROR = "Failed to advertise current control"
ADAPTER_ERROR = "adapter_error"
ADAPTER_CLOSE_ERROR = "Environment adapter close failed: %s"
WIND_ADVERTISE_ERROR = "Failed to advertise wind control"
WIND_SETUP_ERROR = "Wind adapter initialization failed"
CURRENT_SETUP_ERROR = "Current adapter initialization failed"

# Native wavefield transport; direction is radians on Gazebo, degrees on Foxglove.
WAVE_CONTROL_TOPIC = "/gazebo/wavefield/control"
WAVE_PARAMETERS_TOPIC = "/gazebo/wavefield/parameters"
WAVE_PHYSICS_TOPIC = "/gazebo/wavefield/physics"
WAVE_VISUAL_TOPIC = "/gazebo/wavefield/visual"
WAVE_ACK_TOPIC = "/sim/environment/wave_ack"
WAVE_VERSION = "version"
WAVE_CONSUMER = "consumer"
WAVE_LEFT = "left"
WAVE_RIGHT = "right"
WAVE_RENDERER = "visual"
WAVE_PERIOD = "period"
WAVE_DIRECTION = "direction"
WAVE_GAIN = "gain"
WAVE_POINT_HEIGHT = "point_height_m"
WAVE_REPLY_ID = "reply_operation_id"
WAVE_REPLY_STATUS = "reply_status"
WAVE_APPLIED = "applied"
WAVE_BASELINE_HEIGHT = "baseline_height_m"
WAVE_BASELINE_PERIOD = "baseline_period_s"
WAVE_BASELINE_DIRECTION = "baseline_direction_rad"
WAVE_SETUP_ERROR = "Wavefield adapter initialization failed"
WAVE_PUBLISH_ERROR = "wave_publish_failed"
WAVE_NO_SUBSCRIBERS = "wave_no_subscribers"
WAVE_REJECTED = "wave_command_rejected"
WAVE_PHYSICS_UNVERIFIED = "wave_physics_unverified"
WAVE_VISUAL_UNVERIFIED = "wave_visual_unverified"
WAVE_ACK_FRESH_NS = NS_PER_SECOND
WAVE_REPLY_GRACE_NS = NS_PER_SECOND // 2
WAVE_CONFIRM_TOLERANCE = 1e-6
PROTO_DOUBLE = "double_value"
PROTO_INT = "int_value"
PROTO_STRING = "string_value"

LIGHT_NAME = "sun"
LIGHT_CONTROL_SERVICE = "/world/sydney_regatta/light_config"
LIGHT_SCENE_SERVICE = "/world/sydney_regatta/scene/info"
LIGHT_BASE_PATH = "world/light[@name='sun']/diffuse"
LIGHT_SETUP_ERROR = "Light adapter initialization failed"
LIGHT_BASE_ERROR = "Invalid sun baseline"
LIGHT_SCENE_UNAVAILABLE = "light_scene_unavailable"
LIGHT_REJECTED = "light_rejected"
LIGHT_READBACK_UNAVAILABLE = "light_readback_unavailable"
LIGHT_REQUEST_UNKNOWN = "light_request_unknown"
LIGHT_WORKER_BUSY = "light_worker_busy"
LIGHT_REQUEST_MS = 500
LIGHT_SETTLE_S = 0.1
LIGHT_RGB_TOLERANCE = 1e-5
LIGHT_WORKER_JOIN_S = 0.5
LIGHT_WORKER_CONTEXT = "spawn"
LIGHT_SCALE_BASELINE = 1.0
LIGHT_WORKER_ERROR = "Light transport worker failed"
