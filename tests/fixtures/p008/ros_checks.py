"""Проверки реального robot_state_publisher и внешнего издателя РЛС в ROS 2."""

import json
import math
import os
import signal
import subprocess
import sys
import time
import uuid
from contextlib import contextmanager
from pathlib import Path

from check_models import BASE, URDF, VARIANTS, expected_mounts
from check_results import ERROR, NOT_CHECKED, STATUS, capture, successful, write_results

FIXTURE = Path(__file__).resolve().parent
REPORT = "ros.json"
SCENARIO = FIXTURE / "radar_scenario.json"
PUBLISHER = FIXTURE / "radar_publisher.py"
ROS_DOMAIN = "87"
ROS_ENV = {"ROS_DOMAIN_ID": ROS_DOMAIN, "ROS_AUTOMATIC_DISCOVERY_RANGE": "LOCALHOST", "ROS_STATIC_PEERS": ""}
DDS_URI = "CYCLONEDDS_URI"
ROS_LOG_DIR = "ROS_LOG_DIR"
NODE_PREFIX = "p008_"
TF_TOPIC = "/tf_static"
RADAR_SUFFIX = "/radar/scan"
RADAR_FRAME = "radar_link"
RSP = ("ros2", "run", "robot_state_publisher", "robot_state_publisher")
ROS_ARGS, PARAM_FILE, REMAP = "--ros-args", "--params-file", "-r"
ALL_NODES, PARAMS, DESCRIPTION = "/**", "ros__parameters", "robot_description"
RSP_PARAMS = "rsp_{}.yaml"
RSP_LOG = "rsp_{}.log"
RADAR_LOG = "radar_publisher.log"
RSP_CHECKS = ("urdf_on", "urdf_off")
RADAR, TARGET = "radar", "target"
FIELDS = ("x", "y", "z", "range_m", "azimuth_deg")
EXPECTED_POINT = (100.0, 0.0, 0.0, 100.0, 0.0)
REMOVE = "remove\n"
TIMEOUT_S = 30.0
SHUTDOWN_TIMEOUT_S = 5.0
QUEUE_DEPTH = 10
TOLERANCE = 1e-6
BAD_TRANSFORMS = "Неверное дерево фиксированных трансформаций"
BAD_FRAME = "Неверный frame_id обзора"
BAD_FIELDS = "Неверные поля облака отметок"
BAD_POINT = "Ожидалась одна отметка: 100 м, 0°"
BAD_EMPTY = "После удаления цели ожидался пустой обзор"
PROCESS_ERROR = "Процесс завершился с кодом {}: {}"
WAIT_ERROR = "Нет сообщения: {}"
PUBLISHER_BLOCKED = "Не удалось получить первый обзор"
TF_DISCONNECTED = "Проверка ROS 2 не запущена"


@contextmanager
def child(command, log_path, *, stdin=None):
    with log_path.open("w") as log:
        process = subprocess.Popen(command, stdin=stdin, stdout=log, stderr=subprocess.STDOUT, text=True,
                                   start_new_session=True)
        try:
            yield process
        finally:
            try:
                os.killpg(process.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
            try:
                process.wait(timeout=SHUTDOWN_TIMEOUT_S)
            except subprocess.TimeoutExpired:
                pass
            finally:
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                process.wait()


def wait_message(node, process, condition, description, log_path):
    import rclpy

    deadline = time.monotonic() + TIMEOUT_S
    while not condition():
        rclpy.spin_once(node, timeout_sec=0.1)
        if not condition() and process.poll() not in (None, 0):
            raise RuntimeError(PROCESS_ERROR.format(process.returncode, log_path))
        if not condition() and time.monotonic() >= deadline:
            raise TimeoutError(WAIT_ERROR.format(description))


def check_urdf(node, directory, variant, namespace):
    from rclpy.qos import DurabilityPolicy, QoSProfile, ReliabilityPolicy
    from tf2_msgs.msg import TFMessage

    params = directory / RSP_PARAMS.format(variant)
    params.write_text(json.dumps({ALL_NODES: {PARAMS: {DESCRIPTION: (directory / variant / URDF).read_text()}}}))
    topic = namespace + TF_TOPIC + "_" + variant
    log_path = directory / RSP_LOG.format(variant)
    messages = []
    qos = QoSProfile(depth=QUEUE_DEPTH, durability=DurabilityPolicy.TRANSIENT_LOCAL,
                     reliability=ReliabilityPolicy.RELIABLE)
    subscription = node.create_subscription(TFMessage, topic, messages.append, qos)
    command = (*RSP, ROS_ARGS, PARAM_FILE, str(params), REMAP, "__node:=" + NODE_PREFIX + variant,
               REMAP, "__ns:=" + namespace,
               REMAP, TF_TOPIC + ":=" + topic)
    try:
        with child(command, log_path) as process:
            wait_message(node, process, lambda: bool(messages), topic, log_path)
            transforms = {tf.child_frame_id: tf for tf in messages[-1].transforms}
            expected = expected_mounts(variant)
            assert set(transforms) == set(expected), (BAD_TRANSFORMS, tuple(transforms))
            for name, pose in expected.items():
                tf = transforms[name]
                t, q = tf.transform.translation, tf.transform.rotation
                assert tf.header.frame_id == BASE, (BAD_TRANSFORMS, name, tf.header.frame_id)
                assert all(math.isclose(a, b, abs_tol=TOLERANCE) for a, b in zip((t.x, t.y, t.z), pose[:3])), (BAD_TRANSFORMS, name)
                assert max(abs(q.x), abs(q.y), abs(q.z), abs(abs(q.w) - 1.0)) <= TOLERANCE, (BAD_TRANSFORMS, name)
            return {name: expected[name] for name in transforms}
    finally:
        node.destroy_subscription(subscription)


def scan_points(message):
    from sensor_msgs_py import point_cloud2

    assert message.header.frame_id == RADAR_FRAME, (BAD_FRAME, message.header.frame_id)
    assert tuple(field.name for field in message.fields) == FIELDS, BAD_FIELDS
    return [tuple(float(point[name]) for name in FIELDS) for point in point_cloud2.read_points(message, field_names=FIELDS)]


def check_radar(node, directory, namespace, results):
    from sensor_msgs.msg import PointCloud2

    topic = namespace + RADAR_SUFFIX
    scans = []
    subscription = node.create_subscription(PointCloud2, topic, scans.append, QUEUE_DEPTH)
    log_path = directory / RADAR_LOG
    try:
        with child((sys.executable, str(PUBLISHER), str(SCENARIO), topic), log_path, stdin=subprocess.PIPE) as process:
            def receive_first():
                wait_message(node, process, lambda: bool(scans), topic, log_path)
                assert scans[0].header.frame_id == RADAR_FRAME, (BAD_FRAME, scans[0].header.frame_id)
                return scans[0].header.frame_id

            def remove_target():
                first = scan_points(scans[0])
                process.stdin.write(REMOVE)
                process.stdin.flush()
                wait_message(node, process, lambda: len(scans) >= 2, topic, log_path)
                second = scan_points(scans[1])
                assert len(first) == 1 and tuple(first[0]) == EXPECTED_POINT, (BAD_POINT, first)
                assert not second and scans[1].width == 0, (BAD_EMPTY, second)
                if process.wait(timeout=SHUTDOWN_TIMEOUT_S) != 0:
                    raise RuntimeError(PROCESS_ERROR.format(process.returncode, log_path))
                return {"before": first, "after": second}

            if capture(results, RADAR, receive_first):
                capture(results, TARGET, remove_target)
            else:
                results[TARGET] = {STATUS: NOT_CHECKED, ERROR: PUBLISHER_BLOCKED}
    finally:
        node.destroy_subscription(subscription)


def main(directory):
    os.environ.update(ROS_ENV)
    os.environ.pop(DDS_URI, None)
    os.environ[ROS_LOG_DIR] = str(directory / "ros-logs")
    results = {key: {STATUS: NOT_CHECKED, ERROR: TF_DISCONNECTED} for key in (*RSP_CHECKS, RADAR, TARGET)}
    try:
        import rclpy

        rclpy.init()
        namespace = "/" + NODE_PREFIX + uuid.uuid4().hex
        node = rclpy.create_node(NODE_PREFIX + "reader", namespace=namespace)
        try:
            for key, variant in zip(RSP_CHECKS, VARIANTS):
                capture(results, key, lambda: check_urdf(node, directory, variant, namespace))
            check_radar(node, directory, namespace, results)
        finally:
            node.destroy_node()
            rclpy.try_shutdown()
    except Exception as error:
        for row in results.values():
            if row.get(ERROR) == TF_DISCONNECTED:
                row[ERROR] = str(error)
    finally:
        write_results(directory / REPORT, results)
    return successful(results)


if __name__ == "__main__":
    sys.exit(0 if main(Path(sys.argv[1])) else 1)
