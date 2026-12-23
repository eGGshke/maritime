#TODO: Need on classes
import math

import foxglove

last_pose_ns = None


def on_pose(msg):
    global last_pose_ns
    stamp = msg.header.stamp
    ns = stamp.sec * 1_000_000_000 + stamp.nsec

    if last_pose_ns is not None and 0 <= ns - last_pose_ns < 100_000_000:
        return

    for model in msg.pose:
        if model.name != "wamv":
            continue

        p, q = model.position, model.orientation
        yaw = math.atan2(2 * (q.w * q.z + q.x * q.y), 1 - 2 * (q.y * q.y + q.z * q.z))
        data = {"sim_s": ns / 1e9, "x_m": p.x, "y_m": p.y, "z_m": p.z,
                "yaw_deg": math.degrees(yaw)}
        foxglove.log("/wamv/pose", data)

        if last_pose_ns is None:
            print("WAM-V:", data, flush=True)

        last_pose_ns = ns

        break
