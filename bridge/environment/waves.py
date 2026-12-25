import math
from threading import Lock
from time import monotonic_ns

import foxglove
from gz.msgs10.any_pb2 import Any
from gz.msgs10.param_pb2 import Param

from bridge import SIM_TIME_FIELD
from bridge.config.environment import finite_number
from bridge.environment import (
    ACTION_FIELD, CONFIRMED, DIRECTION_FIELD, FAILED, HEIGHT_FIELD, OPERATION_ID_FIELD,
    PERIOD_FIELD, PHYSICS, PROTO_DOUBLE, PROTO_INT, PROTO_STRING, REJECTED, RESET,
    UNVERIFIED, VISUAL, WAVES, WAVE_ACK_FRESH_NS, WAVE_ACK_TOPIC, WAVE_APPLIED,
    WAVE_BASELINE_DIRECTION, WAVE_BASELINE_HEIGHT, WAVE_BASELINE_PERIOD,
    WAVE_CONFIRM_TOLERANCE, WAVE_CONSUMER, WAVE_CONTROL_TOPIC, WAVE_DIRECTION,
    WAVE_GAIN, WAVE_LEFT, WAVE_NO_SUBSCRIBERS, WAVE_PARAMETERS_TOPIC, WAVE_PERIOD,
    WAVE_PHYSICS_TOPIC, WAVE_PHYSICS_UNVERIFIED, WAVE_POINT_HEIGHT, WAVE_PUBLISH_ERROR,
    WAVE_RENDERER, WAVE_REPLY_GRACE_NS, WAVE_REPLY_ID, WAVE_REPLY_STATUS,
    WAVE_REJECTED, WAVE_RIGHT, WAVE_SETUP_ERROR, WAVE_VERSION, WAVE_VISUAL_TOPIC,
    WAVE_VISUAL_UNVERIFIED,
)
from bridge.environment.adapter import AdapterObservation, AdapterResult
from bridge.recording.session import record_event


def read_value(message, key, kind, field):
    if key not in message.params:
        return None
    item = message.params[key]
    return getattr(item, field) if item.type == kind and item.HasField(field) else None


def number(message, key):
    value = read_value(message, key, Any.DOUBLE, PROTO_DOUBLE)
    return value if finite_number(value) else None


def string(message, key):
    return read_value(message, key, Any.STRING, PROTO_STRING)


def version(message):
    return read_value(message, WAVE_VERSION, Any.INT32, PROTO_INT)


def values(message, *, baseline=False):
    keys = (WAVE_BASELINE_HEIGHT, WAVE_BASELINE_PERIOD, WAVE_BASELINE_DIRECTION) if baseline else (
        HEIGHT_FIELD, WAVE_PERIOD, WAVE_DIRECTION)
    height, period, direction = (number(message, key) for key in keys)
    if height is None or period is None or direction is None:
        return None
    if height < 0 or period <= 0 or not 0 <= direction < 2 * math.pi:
        return None
    return {HEIGHT_FIELD: height, PERIOD_FIELD: period, DIRECTION_FIELD: math.degrees(direction)}


def matching(left, right):
    return all(math.isclose(left[key], right[key], abs_tol=WAVE_CONFIRM_TOLERANCE, rel_tol=0)
               for key in (HEIGHT_FIELD, PERIOD_FIELD, DIRECTION_FIELD))


class WavesAdapter:
    def __init__(self, node, state, *, clock_ns=monotonic_ns, log=foxglove.log):
        self._node, self._state, self._clock, self._log = node, state, clock_ns, log
        self._lock = Lock()
        self._publisher = node.advertise(WAVE_CONTROL_TOPIC, Param)
        self._latest = None
        self._acks = {}
        self._operation = None
        self._result = None
        self._subscriptions = []
        if not self._publisher.valid():
            raise RuntimeError(WAVE_SETUP_ERROR)
        for topic, callback in ((WAVE_PARAMETERS_TOPIC, self.on_parameters),
                                (WAVE_PHYSICS_TOPIC, self.on_physics),
                                (WAVE_VISUAL_TOPIC, self.on_visual)):
            if not node.subscribe(Param, topic, callback):
                self.close()
                raise RuntimeError(WAVE_SETUP_ERROR)
            self._subscriptions.append(topic)

    def on_parameters(self, msg):
        initial, actual = values(msg, baseline=True), values(msg)
        rev, applied_id = version(msg), string(msg, OPERATION_ID_FIELD)
        if initial is None or actual is None or rev is None or rev <= 0 or applied_id is None:
            return
        self._state.set_baseline(WAVES, initial)
        with self._lock:
            if self._latest is not None and rev < self._latest[0]:
                return
            changed = self._latest is None or rev != self._latest[0]
            self._latest = (rev, applied_id, actual, string(msg, WAVE_REPLY_ID),
                            string(msg, WAVE_REPLY_STATUS), self._clock())
            if changed:
                self._update_observations()

    def on_physics(self, msg):
        self._on_ack(msg, (WAVE_LEFT, WAVE_RIGHT))

    def on_visual(self, msg):
        self._on_ack(msg, (WAVE_RENDERER,))

    def _on_ack(self, msg, consumers):
        consumer = string(msg, WAVE_CONSUMER)
        actual, rev, operation_id = values(msg), version(msg), string(msg, OPERATION_ID_FIELD)
        if consumer not in consumers or actual is None or rev is None or operation_id is None:
            return
        with self._lock:
            old = self._acks.get(consumer)
            if old is not None and rev < old[0]:
                return
            self._acks[consumer] = (rev, operation_id, actual, self._clock())
            self._update_observations(PHYSICS if consumer in (WAVE_LEFT, WAVE_RIGHT) else VISUAL)
        data = {
            WAVE_CONSUMER: consumer, WAVE_VERSION: rev, OPERATION_ID_FIELD: operation_id,
            **actual, WAVE_GAIN: number(msg, WAVE_GAIN), WAVE_POINT_HEIGHT: number(msg, WAVE_POINT_HEIGHT),
            SIM_TIME_FIELD: number(msg, SIM_TIME_FIELD),
        }
        self._log(WAVE_ACK_TOPIC, data)
        record_event(WAVE_ACK_TOPIC, data)

    def _observations(self):
        if self._latest is None:
            return ()
        rev, operation_id, expected, _, _, _ = self._latest
        now = self._clock()

        def matches(consumer):
            ack = self._acks.get(consumer)
            return (ack is not None and ack[:2] == (rev, operation_id)
                    and now - ack[3] <= WAVE_ACK_FRESH_NS and matching(ack[2], expected))

        observed = []
        if matches(WAVE_LEFT) and matches(WAVE_RIGHT):
            observed.append(AdapterObservation(self._acks[WAVE_LEFT][2], WAVE_PHYSICS_TOPIC, PHYSICS))
        if matches(WAVE_RENDERER):
            observed.append(AdapterObservation(self._acks[WAVE_RENDERER][2], WAVE_VISUAL_TOPIC, VISUAL))
        return tuple(observed)

    def _update_observations(self, channel=None):
        for observation in self._observations():
            if channel is not None and observation.channel != channel:
                continue
            self._state.observe(WAVES, observation.values, observation.source, channel=observation.channel)

    def start(self, operation):
        with self._lock:
            self._operation, self._result = operation, None
        msg = Param()
        for key, value in ((ACTION_FIELD, operation.action), (OPERATION_ID_FIELD, operation.operation_id)):
            msg.params[key].type = Any.STRING
            msg.params[key].string_value = value
        if operation.action != RESET:
            for key, value in ((HEIGHT_FIELD, operation.values[HEIGHT_FIELD]),
                               (WAVE_PERIOD, operation.values[PERIOD_FIELD]),
                               (WAVE_DIRECTION, math.radians(operation.values[DIRECTION_FIELD]))):
                msg.params[key].type = Any.DOUBLE
                msg.params[key].double_value = value
        if not self._publisher.has_connections():
            result = AdapterResult(operation.operation_id, FAILED, reason=WAVE_NO_SUBSCRIBERS)
        elif not self._publisher.publish(msg):
            result = AdapterResult(operation.operation_id, FAILED, reason=WAVE_PUBLISH_ERROR)
        else:
            return
        with self._lock:
            if self._operation is operation:
                self._result = result

    def poll(self, operation_id):
        with self._lock:
            if self._operation is None or self._operation.operation_id != operation_id:
                return None
            if self._result is not None:
                result, self._result, self._operation = self._result, None, None
                return result
            if self._latest is None:
                return None
            rev, applied_id, actual, reply_id, status, _ = self._latest
            if reply_id == operation_id and status == REJECTED:
                self._operation = None
                return AdapterResult(operation_id, FAILED, reason=WAVE_REJECTED)
            if applied_id != operation_id or reply_id != operation_id or status != WAVE_APPLIED:
                return None
            if not matching(self._operation.values, actual):
                self._operation = None
                return AdapterResult(operation_id, FAILED, reason=WAVE_REJECTED)
            observations = self._observations()
            channels = {item.channel for item in observations}
            if channels == {PHYSICS, VISUAL}:
                self._operation = None
                return AdapterResult(operation_id, CONFIRMED, observations)
            if self._clock() >= self._operation.deadline_ns - WAVE_REPLY_GRACE_NS:
                self._operation = None
                reason = WAVE_VISUAL_UNVERIFIED if PHYSICS in channels else WAVE_PHYSICS_UNVERIFIED
                return AdapterResult(operation_id, UNVERIFIED, observations, reason)
            return None

    def cancel(self, operation_id):
        with self._lock:
            if self._operation is not None and self._operation.operation_id == operation_id:
                self._operation, self._result = None, None

    def close(self):
        for topic in self._subscriptions:
            self._node.unsubscribe(topic)
        self._subscriptions.clear()
        self._publisher = None
