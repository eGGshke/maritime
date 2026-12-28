"""Check Gazebo discovery between two processes without starting a simulator."""
import os
import subprocess
import sys
import threading
import time
import uuid

from tests.foxglove_bridge import stop_process

PARTITION_PREFIX = "maritime_loopback_"
PARTITION_ENV = "GZ_PARTITION"
IP_ENV = "GZ_IP"
LOOPBACK = "127.0.0.1"
TOPIC = "/maritime/diagnostics/loopback"
MODULE = "tests.transport_loopback_diagnostics"
PUBLISH = "--publish"
VALUE = 42.0
TIMEOUT = 8.0
INTERVAL = 0.1
SUCCESS = "Gazebo Transport: сообщение получено из другого процесса."
FAILURE = "Gazebo Transport: другое приложение не обнаружено или сообщение не получено."


def publish():
    from gz.msgs10.double_pb2 import Double
    from gz.transport13 import Node

    node = Node()
    publisher = node.advertise(TOPIC, Double)
    while True:
        publisher.publish(Double(data=VALUE))
        time.sleep(INTERVAL)


def main():
    os.environ[PARTITION_ENV] = PARTITION_PREFIX + uuid.uuid4().hex
    os.environ[IP_ENV] = LOOPBACK
    from gz.msgs10.double_pb2 import Double
    from gz.transport13 import Node

    received = threading.Event()

    def on_message(message):
        if message.data == VALUE:
            received.set()

    node = Node()
    if not node.subscribe(Double, TOPIC, on_message):
        print(FAILURE)
        return 1
    child = subprocess.Popen([sys.executable, "-m", MODULE, PUBLISH], start_new_session=True)
    try:
        if received.wait(TIMEOUT):
            print(SUCCESS)
            return 0
        print(FAILURE)
        return 1
    finally:
        stop_process(child)


if __name__ == "__main__":
    if PUBLISH in sys.argv[1:]:
        publish()
    else:
        sys.exit(main())
