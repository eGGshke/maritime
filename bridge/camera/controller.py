from dataclasses import dataclass, field
from math import isfinite
from secrets import token_hex
from threading import Condition, Event, Thread
from time import monotonic

from . import (
    ACTIONS, BUSY, CANCELLED, CONFIRMED, CONFIRM_POLL_S, CONFIRM_TIMEOUT_S, DIRECTIONS, FRESH_S,
    JOIN_TIMEOUT_S, LIMIT, MSG_ACCEPTED, MSG_AUTH, MSG_BUSY, MSG_CANCELLED, MSG_CONFIRMED, MSG_CONNECTING,
    MSG_INVALID, MSG_LIMIT, MSG_OFFLINE, MSG_READY, MSG_REJECTED, MSG_STOPPED, MSG_STOP_UNSUPPORTED, MSG_UNKNOWN,
    REJECTED, REQUEST_WAIT_S, STOP, STOP_SAMPLES, TOLERANCE, TRACK, UNAVAILABLE, UNKNOWN,
)
from .config import MotionConfig
from .isapi import CameraError, Position, RejectedError
from tools.head_tracking import FAILED, MANUAL_OVERRIDE, STOPPED, STALE, MSG_DRIFT


@dataclass(frozen=True)
class Result:
    code: str
    message: str
    position: Position | None = None

    @property
    def success(self):
        return self.code == CONFIRMED


@dataclass(frozen=True)
class Snapshot:
    available: bool
    busy: bool
    stop_available: bool
    position: Position | None
    status: str
    ranges: tuple | None = None


@dataclass
class Operation:
    action: str
    target: tuple | None = None
    lease: str | None = None
    deadline: float | None = None
    cancelled: Event = field(default_factory=Event)
    done: Event = field(default_factory=Event)
    result: Result | None = None

    def finish(self, result):
        self.result = result
        self.done.set()


def clamp(value, lower, upper):
    return min(upper, max(lower, value))


def goal_for(position, capabilities, action, target=None, motion=MotionConfig()):
    if not capabilities.contains(position):
        raise ValueError()
    current = position.values()
    desired = list(current)
    steps = motion.tracking_step if action == TRACK else motion.manual_step
    if action == TRACK:
        if target is None or len(target) != 2 or any(type(item) is not int for item in target):
            raise ValueError()
        desired[:2] = target
    else:
        axis, direction = DIRECTIONS[action]
        desired[axis] += direction * steps[axis]
    return Position(*(clamp(clamp(value, old - step, old + step), low, high)
                      for value, old, step, (low, high) in zip(desired, current, steps, capabilities.ranges)))


def matches(actual, desired):
    return all(abs(a - b) <= tolerance for a, b, tolerance in zip(actual.values(), desired.values(), TOLERANCE))


class PTZController:
    """Единственный поток выполняет ISAPI; стоп отменяет очередь и ожидание цели."""

    def __init__(self, client, gate, motion=MotionConfig()):
        self.client, self.gate = client, gate
        self.motion = motion
        self.condition = Condition()
        self.closed = Event()
        self.capabilities = None
        self.position = None
        self.observed_at = None
        self.status = MSG_CONNECTING
        self.pending = self.active = None
        self.lease = self.anchor = None
        self.tracking_reason = FAILED
        self.thread = Thread(target=self._run, daemon=True)

    def start(self):
        self.thread.start()

    def _fresh(self):
        return (not self.closed.is_set() and not self.gate.blocked.is_set() and self.capabilities is not None
                and self.position is not None and self.observed_at is not None
                and monotonic() - self.observed_at <= FRESH_S and self.capabilities.contains(self.position))

    def snapshot(self):
        with self.condition:
            ready = self._fresh()
            busy = self.active is not None or self.pending is not None
            status = MSG_AUTH if self.gate.blocked.is_set() else self.status
            return Snapshot(ready, busy, ready or (busy and not self.gate.blocked.is_set()),
                            self.position if ready else None, status, self.capabilities.ranges if ready else None)

    def manual(self, action):
        if action not in ACTIONS:
            return Result(REJECTED, MSG_INVALID)
        return self._submit(Operation(action))

    def _disarm(self, reason):
        self.lease = self.anchor = None
        self.tracking_reason = reason
        if self.active is not None and self.active.action == TRACK:
            self.active.cancelled.set()
        if self.pending is not None and self.pending.action == TRACK:
            self.pending.finish(Result(CANCELLED, MSG_CANCELLED))
            self.pending = None

    def arm_tracking(self):
        with self.condition:
            state = self.snapshot()
            if not state.available or state.busy:
                return None, state
            self.lease, self.anchor = token_hex(16), state.position
            self.tracking_reason = None
            return self.lease, state

    def tracking_state(self, lease):
        with self.condition:
            state = self.snapshot()
            if self.lease is not None and not state.available:
                self._disarm(FAILED)
            return state, lease is not None and lease == self.lease, self.tracking_reason

    def disarm_tracking(self, lease):
        with self.condition:
            if lease is not None and lease == self.lease:
                self._disarm(FAILED)

    def track(self, azimuth, elevation, lease, deadline):
        if (type(azimuth) is not int or type(elevation) is not int or not isinstance(deadline, (float, int))
                or not isfinite(deadline) or not isinstance(lease, str)):
            return Result(REJECTED, MSG_INVALID)
        return self._submit(Operation(TRACK, (azimuth, elevation), lease, deadline))

    def _submit(self, operation):
        with self.condition:
            if operation.action != TRACK:
                self._disarm(STOPPED if operation.action == STOP else MANUAL_OVERRIDE)
            elif self.lease is None or operation.lease != self.lease:
                return Result(CANCELLED, MSG_CANCELLED)
            elif monotonic() >= operation.deadline:
                return Result(STALE, MSG_CANCELLED)
            if self.closed.is_set() or self.gate.blocked.is_set():
                return Result(UNAVAILABLE, MSG_AUTH if self.gate.blocked.is_set() else MSG_OFFLINE)
            stop = operation.action == STOP
            if not self._fresh() and not (stop and (self.active or self.pending)):
                return Result(UNAVAILABLE, MSG_OFFLINE)
            existing = (self.active, self.pending)
            if any(item is not None and item.action == STOP for item in existing):
                return Result(BUSY, MSG_BUSY)
            if stop or (operation.action != TRACK and all(item is None or item.action == TRACK for item in existing)):
                if self.active is not None:
                    self.active.cancelled.set()
                if self.pending is not None:
                    self.pending.finish(Result(CANCELLED, MSG_CANCELLED))
                    self.pending = None
            elif any(existing):
                return Result(BUSY, MSG_BUSY)
            self.pending = operation
            self.condition.notify()
        if not operation.done.wait(REQUEST_WAIT_S):
            operation.cancelled.set()
            return Result(UNKNOWN, MSG_UNKNOWN)
        return operation.result

    def _observe(self):
        position = self.client.status()
        with self.condition:
            if self.capabilities is None or not self.capabilities.contains(position):
                raise CameraError()
            self.position, self.observed_at = position, monotonic()
        return position

    def _refresh(self):
        if self.capabilities is None:
            capabilities = self.client.capabilities()
            with self.condition:
                self.capabilities = capabilities
        current = self._observe()
        with self.condition:
            if self.anchor is not None and not matches(current, self.anchor):
                self._disarm(FAILED)
                self.status = MSG_DRIFT
            else:
                self.status = MSG_READY

    def _set_status(self, status):
        with self.condition:
            self.status = status

    def _failed(self):
        with self.condition:
            self._disarm(FAILED)
            self.capabilities = self.position = self.observed_at = None
            self.status = MSG_AUTH if self.gate.blocked.is_set() else MSG_OFFLINE

    def _cancelled(self, operation):
        return self.closed.is_set() or operation.cancelled.is_set() or self.gate.blocked.is_set()

    def _confirm(self, operation, goal=None):
        if goal is None:
            timeout, interval, required = CONFIRM_TIMEOUT_S, CONFIRM_POLL_S, STOP_SAMPLES
        else:
            timeout, required = self.motion.confirm_timeout_s, self.motion.confirm_samples
            interval = (self.motion.tracking_confirm_poll_s if operation.action == TRACK
                        else self.motion.manual_confirm_poll_s)
        deadline, count, anchor = monotonic() + timeout, 0, None
        while monotonic() < deadline:
            if self._cancelled(operation):
                return Result(CANCELLED, MSG_CANCELLED)
            position = self._observe()
            if self._cancelled(operation):
                return Result(CANCELLED, MSG_CANCELLED)
            reference = goal if goal is not None else anchor
            if reference is not None and matches(position, reference):
                count += 1
            else:
                count, anchor = 0, position
            if count >= required and monotonic() <= deadline:
                return Result(CONFIRMED, MSG_STOPPED if goal is None else MSG_CONFIRMED, position)
            operation.cancelled.wait(min(interval, max(0, deadline - monotonic())))
        return Result(UNKNOWN, MSG_UNKNOWN)

    def _execute(self, operation):
        if self._cancelled(operation):
            return Result(CANCELLED, MSG_CANCELLED)
        sent = acknowledged = False
        try:
            if operation.action == STOP:
                if self.capabilities is not None and not self.capabilities.stop_supported:
                    return Result(UNKNOWN, MSG_STOP_UNSUPPORTED)
                sent = True
                self.client.stop()
                acknowledged = True
                self._set_status(MSG_ACCEPTED)
                return self._confirm(operation)
            current = self._observe()  # Не используем сохранённое положение как исходную цель.
            if operation.action == TRACK:
                with self.condition:
                    if self._cancelled(operation) or operation.lease != self.lease:
                        return Result(CANCELLED, MSG_CANCELLED)
                    if self.anchor is None or not matches(current, self.anchor):
                        self._disarm(FAILED)
                        return Result(UNKNOWN, MSG_DRIFT)
                    if monotonic() >= operation.deadline:
                        return Result(STALE, MSG_CANCELLED)
            goal = goal_for(current, self.capabilities, operation.action, operation.target, self.motion)
            if goal == current:
                return Result(LIMIT, MSG_LIMIT, current)
            if self._cancelled(operation):
                return Result(CANCELLED, MSG_CANCELLED)
            if operation.action == TRACK and monotonic() >= operation.deadline:
                return Result(STALE, MSG_CANCELLED)
            sent = True
            self.client.move(goal)
            acknowledged = True
            self._set_status(MSG_ACCEPTED)
            return self._confirm(operation, goal)
        except RejectedError:
            if acknowledged or not sent:
                self._failed()
                return Result(UNKNOWN, MSG_UNKNOWN) if acknowledged else Result(UNAVAILABLE, self.status)
            return Result(UNKNOWN, MSG_STOP_UNSUPPORTED) if operation.action == STOP else Result(REJECTED, MSG_REJECTED)
        except (CameraError, ValueError):
            self._failed()
            return Result(UNKNOWN, MSG_UNKNOWN) if sent else Result(UNAVAILABLE, self.status)

    def _run(self):
        next_refresh = monotonic()
        try:
            while not self.closed.is_set():
                with self.condition:
                    if self.closed.is_set():
                        break
                    remaining = next_refresh - monotonic()
                    if self.pending is None and remaining > 0:
                        self.condition.wait(remaining)
                        continue
                    operation = self.pending
                    self.pending = None
                    self.active = operation
                if operation is not None:
                    result = self._execute(operation)
                    with self.condition:
                        self.status = result.message
                        if operation.action == TRACK and operation.lease == self.lease:
                            if result.code in (CONFIRMED, LIMIT):
                                self.anchor = result.position
                            elif result.code != STALE:
                                self._disarm(FAILED)
                        self.active = None
                        operation.finish(result)
                    next_refresh = monotonic() + self.motion.idle_poll_s
                    continue
                if not self.gate.blocked.is_set():
                    try:
                        self._refresh()
                    except CameraError:
                        self._failed()
                next_refresh = monotonic() + self.motion.idle_poll_s
        finally:
            self.client.close()

    def close(self):
        self.closed.set()
        with self.condition:
            if self.active is not None:
                self.active.cancelled.set()
            if self.pending is not None:
                self.pending.finish(Result(CANCELLED, MSG_CANCELLED))
                self.pending = None
            self.condition.notify_all()
        self.thread.join(JOIN_TIMEOUT_S)
