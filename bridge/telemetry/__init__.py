from bridge import NS_PER_SECOND, SIM_TIME_FIELD, STATUS_FIELD
from bridge.engine import ENGINES, LEFT, RIGHT
from bridge.simulation import AGE_FIELD, FRESH_FIELD

PUBLISH_INTERVAL_NS = NS_PER_SECOND // 10

FOXGLOVE_BATTERY_TOPIC = "/wamv/battery"
BATTERY_LABEL = "Battery:"
SOC_FIELD = "soc_pct"
CHARGE_FIELD = "charge_ah"
CAPACITY_FIELD = "capacity_ah"
VOLTAGE_FIELD = "voltage_v"
CURRENT_FIELD = "current_a"
POWER_FIELD = "power_w"

MODEL_NAME = "wamv"
FOXGLOVE_POSE_TOPIC = "/wamv/pose"
POSE_LABEL = "WAM-V:"
X_FIELD = "x_m"
Y_FIELD = "y_m"
Z_FIELD = "z_m"
YAW_FIELD = "yaw_deg"

ENGINE_JOINT_STATE_TOPIC = "/wamv/engine/joint_state"

ENGINE_JOINTS = {
    LEFT: "left_engine_propeller_joint",
    RIGHT: "right_engine_propeller_joint",
}

ENGINE_BY_JOINT = {
    joint: engine for engine, joint in ENGINE_JOINTS.items()
}

ENGINE_THRUST_TOPICS = {
    engine: f"/model/wamv/joint/{joint}/cmd_thrust"
    for engine, joint in ENGINE_JOINTS.items()
}

ENGINE_STATE_TOPICS = {
    engine: f"/wamv/engine/{engine}/state"
    for engine in ENGINES
}

REQUESTED_FIELD = "requested_running"
ACTUAL_FIELD = "actual_running"
THRUST_FIELD = "thrust_n"
VELOCITY_FIELD = "omega_rad_s"
THRUST_AGE_FIELD = "thrust_age_ms"

HEADER_FIELD = "header"
STAMP_FIELD = "stamp"
AXIS_FIELD = "axis1"

ENGINE_STATE_SCHEMA = {
    "title": "EngineState",
    "type": "object",
    "properties": {
        REQUESTED_FIELD: {"type": "boolean"},
        ACTUAL_FIELD: {"type": ["boolean", "null"]},
        STATUS_FIELD: {"type": "string"},
        THRUST_FIELD: {"type": ["number", "null"]},
        VELOCITY_FIELD: {"type": ["number", "null"]},
        AGE_FIELD: {"type": ["integer", "null"]},
        THRUST_AGE_FIELD: {"type": ["integer", "null"]},
        FRESH_FIELD: {"type": "boolean"},
        SIM_TIME_FIELD: {"type": ["number", "null"]},
    },
}
