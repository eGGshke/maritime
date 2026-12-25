"""Независимое наблюдение за двигателями без Python-моста."""

import math
import os
import time
from dataclasses import dataclass
from functools import partial
from multiprocessing import get_context
from threading import Lock

from tests import PARTITION_ENV, POLL_INTERVAL, STARTUP_TIMEOUT, STATE_TIMEOUT, THRUST_TOPICS, WORLD_STATS


SPAWN = "spawn"
IP_ENV = "GZ_IP"
LOCAL_IP = "127.0.0.1"
JOINT_TOPIC = "/wamv/engine/joint_state"
JOINTS = ("left_engine_propeller_joint", "right_engine_propeller_joint")
AXIS = "axis1"
ZERO_SPEED_RAD_S = 0.1
IPC_TIMEOUT = 2.0
READY = True
SUBSCRIPTION_ERROR = "Не удалось подписаться на {}"
IPC_ERROR = "Не получен ответ независимого наблюдателя Gazebo"
TIMEOUT_ERROR = "Не получено ожидаемое состояние Gazebo: {}"


@dataclass(frozen=True)
class Sample:
    value: float | bool
    received_ns: int
    changed_ns: int


@dataclass(frozen=True)
class Snapshot:
    thrust: tuple[Sample | None, ...]
    omega: tuple[Sample | None, ...]
    paused: Sample | None


def update_sample(previous, value, *, rotation=False):
    now = time.monotonic_ns()
    if previous is None:
        changed = True
    elif rotation:
        changed = (abs(previous.value) > ZERO_SPEED_RAD_S) != (abs(value) > ZERO_SPEED_RAD_S)
    else:
        changed = previous.value != value
    return Sample(value, now, now if changed else previous.changed_ns)


def probe_worker(connection, partition):
    # Gazebo Transport читает раздел при создании первого Node в процессе.
    os.environ[PARTITION_ENV] = partition
    os.environ[IP_ENV] = LOCAL_IP
    from gz.transport13 import Node
    from gz.msgs10.double_pb2 import Double
    from gz.msgs10.model_pb2 import Model
    from gz.msgs10.world_stats_pb2 import WorldStatistics

    node = Node()
    lock = Lock()
    thrust = [None] * len(JOINTS)
    omega = [None] * len(JOINTS)
    paused = None
    joint_indices = {name: index for index, name in enumerate(JOINTS)}

    def on_thrust(index, msg):
        with lock:
            thrust[index] = update_sample(thrust[index], msg.data) if math.isfinite(msg.data) else None

    def on_joints(msg):
        with lock:
            for joint in msg.joint:
                index = joint_indices.get(joint.name)
                if index is not None and joint.HasField(AXIS):
                    value = joint.axis1.velocity
                    omega[index] = update_sample(omega[index], value, rotation=True) if math.isfinite(value) else None

    def on_stats(msg):
        nonlocal paused
        with lock:
            paused = update_sample(paused, msg.paused)

    try:
        subscriptions = [(Double, topic, partial(on_thrust, index)) for index, topic in enumerate(THRUST_TOPICS)]
        subscriptions.extend(((Model, JOINT_TOPIC, on_joints), (WorldStatistics, WORLD_STATS, on_stats)))
        for message_type, topic, callback in subscriptions:
            if not node.subscribe(message_type, topic, callback):
                raise RuntimeError(SUBSCRIPTION_ERROR.format(topic))
        connection.send(READY)
        # Ответы по IPC отправляются только главным потоком процесса.
        while connection.recv() is not None:
            with lock:
                snapshot = Snapshot(tuple(thrust), tuple(omega), paused)
            connection.send(snapshot)
    except (EOFError, BrokenPipeError):
        pass
    finally:
        connection.close()


class GazeboProbe:
    def __init__(self, partition):
        context = get_context(SPAWN)
        self._connection, remote = context.Pipe()
        self._process = context.Process(target=probe_worker, args=(remote, partition), daemon=True)
        try:
            self._process.start()
        except BaseException:
            self._connection.close()
            raise
        finally:
            remote.close()
        try:
            if self._receive(STARTUP_TIMEOUT) is not READY:
                raise RuntimeError(IPC_ERROR)
        except BaseException:
            self.close()
            raise

    def _receive(self, timeout=IPC_TIMEOUT):
        if not self._connection.poll(timeout):
            raise TimeoutError(IPC_ERROR)
        return self._connection.recv()

    def snapshot(self):
        self._connection.send(READY)
        return self._receive()

    def wait_until(self, predicate, timeout=STATE_TIMEOUT):
        deadline = time.monotonic() + timeout
        snapshot = None
        while time.monotonic() < deadline:
            snapshot = self.snapshot()
            if predicate(snapshot):
                return snapshot
            time.sleep(POLL_INTERVAL)
        raise AssertionError(TIMEOUT_ERROR.format(snapshot))

    def close(self):
        try:
            if self._process.is_alive():
                self._connection.send(None)
        except (EOFError, OSError):
            pass
        finally:
            self._connection.close()
        self._process.join(IPC_TIMEOUT)
        if self._process.is_alive():
            self._process.kill()
            self._process.join()
