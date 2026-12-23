"""Run from maritime with source env.sh and .venv/bin/python -m tests.battery_integration."""
import math
import os
import socket
import subprocess
import sys
import time
import uuid
from contextlib import contextmanager

from check import read_samples


@contextmanager
def process(*args):
    child = subprocess.Popen(args)
    try:
        yield child
    finally:
        child.terminate()
        try:
            child.wait(timeout=5)
        except subprocess.TimeoutExpired:
            child.kill()
            child.wait()


def main():
    # Set the partition before loading Gazebo Transport or starting any children.
    os.environ["GZ_PARTITION"] = "battery_test_" + uuid.uuid4().hex
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    os.environ["WAMV_PORT"] = str(port)
    from gz.transport13 import Node
    from gz.msgs10.boolean_pb2 import Boolean
    from gz.msgs10.double_pb2 import Double
    from gz.msgs10.world_control_pb2 import WorldControl

    node = Node()
    props = [node.advertise(f"/model/wamv/joint/{side}_engine_propeller_joint/cmd_thrust",
                            Double) for side in ("left", "right")]
    charger = {action: node.advertise(f"/model/wamv/battery/main/recharge/{action}",
                                      Boolean) for action in ("start", "stop")}

    def measure(left, right):
        for pub, force in zip(props, (left, right)):
            pub.publish(Double(data=force))
        # Allow ten time constants for the filter, measured on the server clock.
        now = read_samples(port)["/wamv/battery"][-1]["sim_s"]
        first, last = read_samples(port, since_s=now + 1.0)["/wamv/battery"]
        dt = last["sim_s"] - first["sim_s"]
        current = last["current_a"]
        # Check that simulation time, charge and current agree, including sign.
        measured = (last["charge_ah"] - first["charge_ah"]) * 3600 / dt
        assert math.isclose(measured, current, abs_tol=0.03), (first, last)
        assert math.isclose(last["soc_pct"], 100 * last["charge_ah"] / last["capacity_ah"])
        print(f"{left:3} N {right:3} N  {current:+7.3f} A  {last['soc_pct']:.6f} %")
        return current

    def pause(value):
        ok, reply = node.request("/world/sydney_regatta/control", WorldControl(pause=value),
                                 WorldControl, Boolean, 3000)
        assert ok and reply.data

    with process("gz", "sim", "-s", "-r", "-v", "2", "--render-engine-api-backend",
                 "metal", os.environ["WORLD"]) as server, \
            process(sys.executable, "bridge.py") as bridge:
        deadline = time.monotonic() + 20
        while not all(pub.has_connections() for pub in [*props, *charger.values()]):
            assert server.poll() is None and bridge.poll() is None
            if time.monotonic() >= deadline:
                raise TimeoutError("Gazebo did not connect to thrusters and charger")
            time.sleep(0.1)

        idle = measure(0, 0)
        slow = measure(20, 0)
        left = measure(40, 0)
        right = measure(0, -40)
        both = measure(40, 40)
        assert both < left < slow < idle < 0
        assert math.isclose(left, right, rel_tol=0.02)
        assert math.isclose(both - idle, 2 * (left - idle), rel_tol=0.03)
        assert math.isclose(measure(0, 0), idle, abs_tol=0.03)
        charger["start"].publish(Boolean(data=True))
        charging = measure(0, 0)
        assert charging > 0
        before = read_samples(port)["/wamv/battery"][-1]
        pause(True)
        time.sleep(1.0)
        pause(False)
        after = read_samples(port)["/wamv/battery"][0]
        dt = after["sim_s"] - before["sim_s"]
        assert 0 < dt < 0.75
        assert math.isclose((after["charge_ah"] - before["charge_ah"]) * 3600,
                            charging * dt, abs_tol=0.01)
        charger["stop"].publish(Boolean(data=True))
        assert math.isclose(measure(0, 0), idle, abs_tol=0.03)


if __name__ == "__main__":
    main()
