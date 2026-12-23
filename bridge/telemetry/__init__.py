from bridge import NS_PER_SECOND, SIM_TIME_FIELD, STATUS_FIELD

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
