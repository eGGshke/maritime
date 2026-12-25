#TODO: Need on classes
import math

import foxglove
from bridge.metrics import METRICS_TOPIC
from bridge.recording.session import record_event

from bridge.telemetry import (
    FOXGLOVE_POSE_TOPIC,
    MODEL_NAME,
    NS_PER_SECOND,
    POSE_LABEL,
    PUBLISH_INTERVAL_NS,
    SIM_TIME_FIELD,
    X_FIELD,
    YAW_FIELD,
    Y_FIELD,
    Z_FIELD,
)

last_pose_ns = None


def on_pose(msg, *, metrics=None, metrics_channel=None):
    global last_pose_ns
    stamp = msg.header.stamp
    ns = stamp.sec * NS_PER_SECOND + stamp.nsec

    if last_pose_ns is not None and 0 <= ns - last_pose_ns < PUBLISH_INTERVAL_NS:
        return

    for model in msg.pose:
        if model.name != MODEL_NAME:
            continue

        p, q = model.position, model.orientation
        yaw = math.atan2(2 * (q.w * q.z + q.x * q.y), 1 - 2 * (q.y * q.y + q.z * q.z))
        data = {
            SIM_TIME_FIELD: ns / NS_PER_SECOND,
            X_FIELD: p.x,
            Y_FIELD: p.y,
            Z_FIELD: p.z,
            YAW_FIELD: math.degrees(yaw),
        }
        foxglove.log(FOXGLOVE_POSE_TOPIC, data)
        record_event(FOXGLOVE_POSE_TOPIC, data)
        if metrics is not None:
            measurement = metrics.update(ns / NS_PER_SECOND, (p.x, p.y, p.z), (q.x, q.y, q.z, q.w))
            if metrics_channel is not None:
                metrics_channel.log(measurement)
            else:
                foxglove.log(METRICS_TOPIC, measurement)
            record_event(METRICS_TOPIC, measurement)

        if last_pose_ns is None:
            print(POSE_LABEL, data, flush=True)

        last_pose_ns = ns

        break
