"""Check Gazebo discovery with two separate processes without starting a world."""
import os
import subprocess
import sys
import time
import uuid
from pathlib import Path

TOPIC = "/maritime/test/discovery"
PUBLISH = "publish"
SUBSCRIBE = "subscribe"


def publish():
    from gz.msgs10.double_pb2 import Double
    from gz.transport13 import Node
    node = Node()
    publisher = node.advertise(TOPIC, Double)
    for _ in range(50):
        publisher.publish(Double(data=1.0))
        time.sleep(.1)


def subscribe():
    from threading import Event
    from gz.msgs10.double_pb2 import Double
    from gz.transport13 import Node
    received = Event()
    node = Node()
    assert node.subscribe(Double, TOPIC, lambda msg: received.set())
    assert received.wait(6), "Gazebo Transport cross-process discovery did not deliver a sample"


def main():
    if len(sys.argv) > 1:
        (publish if sys.argv[1] == PUBLISH else subscribe)()
        return
    env = dict(os.environ, GZ_PARTITION="transport_test_" + uuid.uuid4().hex, GZ_IP="127.0.0.1")
    args = [sys.executable, str(Path(__file__).resolve())]
    with subprocess.Popen([*args, PUBLISH], env=env) as child:
        try:
            subprocess.run([*args, SUBSCRIBE], env=env, check=True, timeout=10)
        finally:
            if child.poll() is None:
                child.terminate()


if __name__ == "__main__":
    main()
