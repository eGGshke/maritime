from bridge import SIM_TIME_FIELD
from bridge.telemetry import X_FIELD, Y_FIELD, Z_FIELD, YAW_FIELD

METRICS_TOPIC = "/wamv/environment/metrics"
ROLL_FIELD = "roll_deg"
PITCH_FIELD = "pitch_deg"
VALID_FIELD = "valid"
REASON_FIELD = "reason"
WINDOW_FIELD = "window"
WINDOW_START = "start_s"
WINDOW_END = "end_s"
SAMPLES_FIELD = "samples"
MISSING_FRACTION = "missing_fraction"
DX_FIELD = "east_m"
DY_FIELD = "north_m"
DISTANCE_FIELD = "displacement_m"
SPEED_FIELD = "drift_mps"
ROLL_MEAN = "roll_mean_deg"
PITCH_MEAN = "pitch_mean_deg"
ROLL_RMS = "roll_rms_deg"
PITCH_RMS = "pitch_rms_deg"
ENGINES_FIELD = "engines"
ENGINE_HISTORY_FIELD = "engines_stopped"
NOT_ENOUGH = "insufficient_samples"
INVALID_POSE = "invalid_pose"
TIME_GAP = "pose_time_gap"
TIME_RESET = "pose_time_reset"
WINDOW_SECONDS = 10.0
GAP_SECONDS = 0.5
SAMPLE_SECONDS = 0.1
MIN_QUATERNION_NORM = 1e-12
METRICS_SCHEMA = {
    "title": "EnvironmentMetrics", "type": "object",
    "properties": {
        SIM_TIME_FIELD: {"type": ["number", "null"]},
        **{field: {"type": ["number", "null"]} for field in
           (X_FIELD, Y_FIELD, Z_FIELD, ROLL_FIELD, PITCH_FIELD, YAW_FIELD)},
        VALID_FIELD: {"type": "boolean"}, REASON_FIELD: {"type": ["string", "null"]},
        ENGINES_FIELD: {"type": "object", "additionalProperties": True},
        WINDOW_FIELD: {"type": ["object", "null"], "properties": {
            **{field: {"type": "number"} for field in
               (WINDOW_START, WINDOW_END, MISSING_FRACTION, DX_FIELD, DY_FIELD, DISTANCE_FIELD,
                SPEED_FIELD, ROLL_MEAN, PITCH_MEAN, ROLL_RMS, PITCH_RMS)},
            SAMPLES_FIELD: {"type": "integer"}, ENGINE_HISTORY_FIELD: {"type": "boolean"},
        }},
    },
}
