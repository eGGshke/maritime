import logging
import math
from multiprocessing import get_context
from time import sleep
from xml.etree.ElementTree import parse

from gz.msgs10.boolean_pb2 import Boolean
from gz.msgs10.empty_pb2 import Empty
from gz.msgs10.light_pb2 import Light
from gz.msgs10.scene_pb2 import Scene
from gz.transport13 import Node

from bridge.environment import (
    CONFIRMED, DIFFUSE_FIELD, FAILED, LIGHT_BASE_ERROR, LIGHT_BASE_PATH,
    LIGHT_CONTROL_SERVICE, LIGHT_NAME, LIGHT_READBACK_UNAVAILABLE, LIGHT_REJECTED,
    LIGHT_REQUEST_MS, LIGHT_REQUEST_UNKNOWN, LIGHT_RGB_TOLERANCE, LIGHT_SCENE_SERVICE,
    LIGHT_SCENE_UNAVAILABLE, LIGHT_SETTLE_S, LIGHT_WORKER_BUSY, LIGHT_WORKER_CONTEXT,
    LIGHT_WORKER_ERROR, LIGHT_WORKER_JOIN_S, UNKNOWN, UNVERIFIED,
)
from bridge.environment.adapter import AdapterObservation, AdapterResult


def load_light_baseline(path):
    raw = parse(path).findtext(LIGHT_BASE_PATH)
    if not raw:
        raise ValueError(LIGHT_BASE_ERROR)
    values = tuple(map(float, raw.split()))
    if len(values) != 4 or not all(math.isfinite(value) and 0 <= value <= 1 for value in values):
        raise ValueError(LIGHT_BASE_ERROR)
    if not any(values[:3]):
        raise ValueError(LIGHT_BASE_ERROR)
    return values


def scaled_light(source, rgb, scale):
    message = Light()
    message.CopyFrom(source)
    message.diffuse.r, message.diffuse.g, message.diffuse.b = (value * scale for value in rgb)
    return message


def light_scale(light, rgb):
    observed = (light.diffuse.r, light.diffuse.g, light.diffuse.b)
    ratios = [value / base for value, base in zip(observed, rgb) if base > 0]
    if not ratios:
        return None
    scale = sum(ratios) / len(ratios)
    if not all(math.isclose(value, base * scale, abs_tol=LIGHT_RGB_TOLERANCE, rel_tol=0)
               for value, base in zip(observed, rgb)):
        return None
    return scale if math.isfinite(scale) else None


def read_sun(node):
    # Scene is read in the isolated process, never in the bridge heartbeat loop.
    ok, scene = node.request(LIGHT_SCENE_SERVICE, Empty(), Empty, Scene, LIGHT_REQUEST_MS)
    if ok:
        lights = [light for light in scene.light if light.name == LIGHT_NAME]
        if len(lights) == 1:
            return lights[0]
    return None


def apply_light(node, operation_id, scale, rgb):
    source = read_sun(node)
    if source is None:
        return AdapterResult(operation_id, FAILED, reason=LIGHT_SCENE_UNAVAILABLE)
    request = scaled_light(source, rgb, scale)
    ok, reply = node.request(LIGHT_CONTROL_SERVICE, request, Light, Boolean, LIGHT_REQUEST_MS)
    if not ok:
        return AdapterResult(operation_id, UNKNOWN, reason=LIGHT_REQUEST_UNKNOWN)
    if not reply.data:
        return AdapterResult(operation_id, FAILED, reason=LIGHT_REJECTED)
    sleep(LIGHT_SETTLE_S)
    current = read_sun(node)
    observed = light_scale(current, rgb) if current is not None else None
    if observed is not None:
        observation = AdapterObservation({DIFFUSE_FIELD: observed}, LIGHT_SCENE_SERVICE)
        if math.isclose(observed, scale, abs_tol=LIGHT_RGB_TOLERANCE, rel_tol=0):
            return AdapterResult(operation_id, CONFIRMED, (observation,))
        return AdapterResult(operation_id, UNVERIFIED, (observation,), LIGHT_READBACK_UNAVAILABLE)
    return AdapterResult(operation_id, UNVERIFIED, reason=LIGHT_READBACK_UNAVAILABLE)


def worker(connection, rgb):
    try:
        node = Node()
        while True:
            command = connection.recv()
            if command is None:
                return
            operation_id, scale = command
            try:
                result = apply_light(node, operation_id, scale, rgb)
            except Exception:
                logging.getLogger(__name__).exception(LIGHT_WORKER_ERROR)
                result = AdapterResult(operation_id, UNKNOWN, reason=LIGHT_REQUEST_UNKNOWN)
            connection.send(result)
    except (EOFError, OSError):
        pass
    finally:
        connection.close()


class LightAdapter:
    def __init__(self, rgba):
        context = get_context(LIGHT_WORKER_CONTEXT)
        self._connection, remote = context.Pipe()
        self._worker = context.Process(target=worker, args=(remote, rgba[:3]), daemon=True)
        self._pending = None
        self._result = None
        try:
            self._worker.start()
        except BaseException:
            self._connection.close()
            raise
        finally:
            remote.close()

    def start(self, operation):
        self._result = None
        if self._pending is not None and self._connection.poll():
            self._connection.recv()
            self._pending = None
        if self._pending is not None or not self._worker.is_alive():
            self._result = AdapterResult(operation.operation_id, FAILED, reason=LIGHT_WORKER_BUSY)
            return
        self._connection.send((operation.operation_id, operation.values[DIFFUSE_FIELD]))
        self._pending = operation.operation_id

    def poll(self, operation_id):
        if self._result is not None and self._result.operation_id == operation_id:
            result, self._result = self._result, None
            return result
        if self._pending != operation_id or not self._connection.poll():
            return None
        self._pending = None
        result = self._connection.recv()
        return result if result.operation_id == operation_id else None

    def cancel(self, operation_id):
        # A dispatched service is not reversible; discard its late response on next start.
        if self._result is not None and self._result.operation_id == operation_id:
            self._result = None

    def close(self):
        try:
            self._connection.send(None)
        except (BrokenPipeError, OSError):
            pass
        self._worker.join(LIGHT_WORKER_JOIN_S)
        if self._worker.is_alive():
            self._worker.terminate()
            self._worker.join()
        self._connection.close()
