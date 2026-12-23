"""Verify the WASD plugin on its own Gazebo server and Foxglove bridge."""
import math
import os
import socket
import sys
import time
import uuid

from check import read_samples
from tests.battery_integration import process


def main():
    os.environ["GZ_PARTITION"] = "wasd_test_" + uuid.uuid4().hex
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    os.environ["WAMV_PORT"] = str(port)
    from gz.transport13 import Node
    from gz.msgs10.int32_pb2 import Int32
    from gz.msgs10.double_pb2 import Double

    node = Node()
    keyboard = node.advertise("/model/wamv/keyboard", Int32)
    thrust = [None, None]
    rotors = [None, None]
    for i, side in enumerate(("left", "right")):
        prefix = f"/model/wamv/joint/{side}_engine_propeller_joint/"
        node.subscribe(Double, prefix + "cmd_thrust",
                       lambda msg, index=i: thrust.__setitem__(index, msg.data))
        node.subscribe(Double, prefix + "ang_vel",
                       lambda msg, index=i: rotors.__setitem__(index, msg.data))

    def hold(keys, duration, expected):
        until = time.monotonic() + duration
        while time.monotonic() < until:
            keyboard.publish(Int32(data=keys))
            time.sleep(0.05)
        assert thrust == expected, (keys, thrust, expected)
        for omega, force in zip(rotors, expected):
            assert (omega == 0 if force == 0 else omega * force > 0), (omega, force)

    with process("gz", "sim", "-s", "-r", "-v", "2", "--render-engine-api-backend",
                 "metal", os.environ["WORLD"]), process(sys.executable, "bridge.py"):
        deadline = time.monotonic() + 20
        while not keyboard.has_connections() or None in rotors:
            if time.monotonic() > deadline:
                raise TimeoutError("Gazebo keyboard or thrusters unavailable")
            time.sleep(0.1)
        before = read_samples(port, since_s=1.0)["/wamv/pose"][-1]
        hold(1, 2.0, [40, 40])
        samples = read_samples(port)
        after = samples["/wamv/pose"][-1]
        yaw = math.radians(before["yaw_deg"])
        forward = ((after["x_m"] - before["x_m"]) * math.cos(yaw)
                   + (after["y_m"] - before["y_m"]) * math.sin(yaw))
        current = samples["/wamv/battery"][-1]["current_a"]
        print(f"W: {forward:.3f} m forward, {current:.2f} A")
        assert forward > 0.1 and current < -10
        # No release message. The watchdog must stop both propellers.
        time.sleep(0.45)
        assert thrust == [0, 0] and rotors == [0, 0], (thrust, rotors)
        hold(2, 1.5, [-20, 20])
        a = read_samples(port)["/wamv/pose"][-1]["yaw_deg"]
        hold(8, 2.5, [20, -20])
        d = read_samples(port)["/wamv/pose"][-1]["yaw_deg"]
        print(f"Yaw: {after['yaw_deg']:.2f} -> A {a:.2f} -> D {d:.2f}")
        assert a > after["yaw_deg"] and d < a
        hold(4, 0.3, [-40, -40])
        hold(3, 0.3, [20, 60])
        hold(9, 0.3, [60, 20])
        hold(5, 0.2, [0, 0])
        hold(1, 0.2, [40, 40])
        hold(0, 0.15, [0, 0])
        print("WASD, steering, contradictory keys, release and timeout OK")


if __name__ == "__main__":
    main()
