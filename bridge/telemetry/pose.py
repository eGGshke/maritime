#TODO: Need on classes
import math

import foxglove

from bridge.telemetry import SIM_TIME_FIELD

MODEL_NAME = "wamv"
FOXGLOVE_POSE_TOPIC = "/wamv/pose"
POSE_LABEL = "WAM-V:"
X_FIELD = "x_m"
Y_FIELD = "y_m"
Z_FIELD = "z_m"
YAW_FIELD = "yaw_deg"

last_pose_ns = None


def on_pose(msg):
    global last_pose_ns
    stamp = msg.header.stamp
    ns = stamp.sec * 1_000_000_000 + stamp.nsec

    if last_pose_ns is not None and 0 <= ns - last_pose_ns < 100_000_000:
        return

    for model in msg.pose:
        if model.name != MODEL_NAME:
            continue

        p, q = model.position, model.orientation
        yaw = math.atan2(2 * (q.w * q.z + q.x * q.y), 1 - 2 * (q.y * q.y + q.z * q.z))
        data = {
            SIM_TIME_FIELD: ns / 1e9,
            X_FIELD: p.x,
            Y_FIELD: p.y,
            Z_FIELD: p.z,
            YAW_FIELD: math.degrees(yaw),
        }
        foxglove.log(FOXGLOVE_POSE_TOPIC, data)

        if last_pose_ns is None:
            print(POSE_LABEL, data, flush=True)

        last_pose_ns = ns

        break
