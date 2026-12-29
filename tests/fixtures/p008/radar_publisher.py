"""Внешний тестовый издатель обзора РЛС; удаление цели по сигналу читателя."""

import json
import math
import sys
import time
from pathlib import Path

import rclpy
from rclpy.duration import Duration
from sensor_msgs.msg import PointCloud2, PointField
from sensor_msgs_py import point_cloud2
from std_msgs.msg import Header

FRAME, TARGETS, POSITION = "frame_id", "targets", "position_m"
FIELDS = ("x", "y", "z", "range_m", "azimuth_deg")
FLOAT_BYTES = 4
NODE = "p008_radar_publisher"
REMOVE = "remove"
DISCOVERY_TIMEOUT_S = 20.0
ACK_TIMEOUT_S = 5.0
QUEUE_DEPTH = 10
DISCOVERY_ERROR = "Нет подписчика тестового обзора"
ACK_ERROR = "Обзор не подтверждён подписчиком"
REMOVE_ERROR = "Не получен сигнал удаления цели"


def publish_scan(node, publisher, frame, targets):
    fields = [PointField(name=name, offset=index * FLOAT_BYTES, datatype=PointField.FLOAT32, count=1)
              for index, name in enumerate(FIELDS)]
    points = []
    for target in targets:
        x, y, z = target[POSITION]
        points.append((x, y, z, math.hypot(x, y, z), math.degrees(math.atan2(y, x))))
    header = Header(frame_id=frame, stamp=node.get_clock().now().to_msg())
    publisher.publish(point_cloud2.create_cloud(header, fields, points))
    if not publisher.wait_for_all_acked(Duration(seconds=ACK_TIMEOUT_S)):
        raise TimeoutError(ACK_ERROR)


def main(scenario, topic):
    data = json.loads(scenario.read_text())
    targets = data[TARGETS]
    rclpy.init()
    node = rclpy.create_node(NODE)
    try:
        publisher = node.create_publisher(PointCloud2, topic, QUEUE_DEPTH)
        deadline = time.monotonic() + DISCOVERY_TIMEOUT_S
        while not publisher.get_subscription_count():
            if time.monotonic() >= deadline:
                raise TimeoutError(DISCOVERY_ERROR)
            rclpy.spin_once(node, timeout_sec=0.1)
        publish_scan(node, publisher, data[FRAME], targets)
        if sys.stdin.readline().strip() != REMOVE:
            raise RuntimeError(REMOVE_ERROR)
        targets.clear()
        publish_scan(node, publisher, data[FRAME], targets)
    finally:
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == "__main__":
    main(Path(sys.argv[1]), sys.argv[2])
