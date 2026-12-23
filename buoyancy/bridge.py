"""Sample the floating model at 10 Hz of simulation time."""
import signal
import foxglove
from gz.transport13 import Node
from gz.msgs10.pose_v_pb2 import Pose_V

last = None

def on_pose(msg):
    global last
    stamp = msg.header.stamp
    now = stamp.sec * 1_000_000_000 + stamp.nsec
    if last is not None and 0 <= now - last < 100_000_000:
        return
    for model in msg.pose:
        if model.name == "lighter_than_water":
            data = {"sim_s": now / 1e9, "z_m": model.position.z}
            foxglove.log("/gazebo/float", data)
            if last is None:
                print("First sample:", data, flush=True)
            last = now
            break

if __name__ == "__main__":
    server = foxglove.start_server(name="Gazebo Buoyancy", host="127.0.0.1", port=8765)
    node = Node()
    node.subscribe(Pose_V, "/world/buoyancy/dynamic_pose/info", on_pose)
    try:
        while True:
            signal.pause()
    except KeyboardInterrupt:
        server.stop()
