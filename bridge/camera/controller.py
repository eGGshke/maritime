from dataclasses import dataclass, field
from math import isfinite
from secrets import token_hex
from threading import Condition, Event, Thread
from time import monotonic

from . import (
    ACTIONS, ACCEPTED, BUSY, CANCELLED, CONFIRMED, CONFIRM_POLL_S, CONFIRM_TIMEOUT_S, CONTINUOUS, DIRECTIONS, FRESH_S,
    JOIN_TIMEOUT_S, LIMIT, MSG_ACCEPTED, MSG_AUTH, MSG_BUSY, MSG_CANCELLED, MSG_CONFIRMED, MSG_CONNECTING,
    MSG_INVALID, MSG_LIMIT, MSG_OFFLINE, MSG_READY, MSG_REJECTED, MSG_STOPPED, MSG_STOP_UNSUPPORTED, MSG_UNKNOWN,
    REJECTED, REQUEST_WAIT_S, STOP, STOP_SAMPLES, TOLERANCE, TRACK, UNAVAILABLE, UNKNOWN,
    MS_PER_S, NATIVE_SCALE, MSG_VELOCITY_ACCEPTED, MSG_VELOCITY_FAULT, MSG_VELOCITY_PROGRESS, MSG_MOMENTARY_UNVERIFIED,
    MSG_MOMENTARY_UNSUPPORTED,
)
from .config import MotionConfig
from .isapi import CameraError, Position, RejectedError, TransportError
from .velocity import VelocityLoop
from tools.head_tracking import (CONNECTION_LOST, FAILED, MANUAL_OVERRIDE, SOURCE_TIMEOUT, STOPPED, STALE,
                                 MSG_DRIFT, MSG_TIMEOUT, TIMEOUT_MS)


@dataclass(frozen=True)
class Result:
    code: str
    message: str
    position: Position | None = None
    retryable: bool = False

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
    tracking_error: str | None = None
    recoverable: bool = False
    manual_epoch: str | None = None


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
        self.status_latency_s = 0.0
        self.status = MSG_CONNECTING
        self.pending = self.active = None
        self.lease = self.anchor = None
        self.tracking_reason = FAILED
        self.tracking_error = None
        self.tracking_deadline = None
        self.tracking_target = self.target_deadline = None
        self.manual_epoch = None
        self.velocity = VelocityLoop(motion.velocity, motion.confirm_timeout_s)
        self.velocity_deadline = None
        self.velocity_fault = False
        self.recover_stop_at = None
        self.recovery_confirmed = False
        self.thread = Thread(target=self._run, daemon=True)

    def start(self):
        self.thread.start()

    def _fresh(self):
        return (not self.closed.is_set() and not self.gate.blocked.is_set() and not self.velocity_fault
                and self.capabilities is not None
                and self.position is not None and self.observed_at is not None
                and monotonic() - self.observed_at <= FRESH_S and self.capabilities.contains(self.position))

    def snapshot(self):
        with self.condition:
            ready = self._fresh()
            busy = self.active is not None or self.pending is not None or self.recover_stop_at is not None
            status = MSG_AUTH if self.gate.blocked.is_set() else self.status
            stop_available = (not self.closed.is_set() and not self.gate.blocked.is_set()
                              and (ready or busy or self.velocity_fault))
            return Snapshot(ready, busy, stop_available,
                            self.position if ready else None, status, self.capabilities.ranges if ready else None,
                            self.tracking_error, self._recovery_allowed(), self.manual_epoch)

    def manual(self, action):
        if action not in ACTIONS:
            return Result(REJECTED, MSG_INVALID)
        return self._submit(Operation(action))

    def _disarm(self, reason, detail=None):
        self.lease = self.anchor = None
        self.tracking_reason = reason
        self.tracking_error = detail
        self.tracking_deadline = None
        self.tracking_target = self.target_deadline = None
        self.recovery_confirmed = False
        if self.active is not None and self.active.action == TRACK:
            self.active.cancelled.set()
        if self.pending is not None and self.pending.action == TRACK:
            self.pending.finish(Result(CANCELLED, MSG_CANCELLED))
            self.pending = None
        self.condition.notify_all()

    def _expire_tracking(self, now):
        if self.tracking_deadline is not None and now >= self.tracking_deadline:
            self._disarm(SOURCE_TIMEOUT, MSG_TIMEOUT)

    def _renew_tracking(self, deadline, now, target=None):
        # Продление аренды не продлевает уже отправленный импульс.
        if self.motion.velocity.mode == CONTINUOUS and type(deadline) in (float, int) and isfinite(deadline) and deadline > now:
            capped = min(deadline, now + TIMEOUT_MS / MS_PER_S)
            self.tracking_deadline = max(self.tracking_deadline or capped, capped)
            if (isinstance(target, (tuple, list)) and len(target) == 2 and all(type(value) is int for value in target)
                    and (self.target_deadline is None or capped >= self.target_deadline)):
                self.tracking_target, self.target_deadline = tuple(target), capped
            self.condition.notify_all()

    def _recovery_allowed(self):
        return (self.motion.velocity.mode == CONTINUOUS and self.motion.velocity.verified
                and not self.gate.blocked.is_set() and (not self.velocity_fault or self.recover_stop_at is not None)
                and (self.tracking_reason in (CONNECTION_LOST, SOURCE_TIMEOUT, None)
                     or self.tracking_reason == FAILED and self.tracking_error is None))

    def _tracking_blocker(self):
        if self.motion.velocity.mode == CONTINUOUS:
            if not self.motion.velocity.verified:
                return MSG_MOMENTARY_UNVERIFIED
            if not self.capabilities.stop_supported or not self.capabilities.momentary_supported:
                return MSG_MOMENTARY_UNSUPPORTED
        return None

    def arm_tracking(self, recover=False, manual_epoch=None):
        with self.condition:
            self._expire_tracking(monotonic())
            state = self.snapshot()
            if recover and (self.motion.velocity.mode != CONTINUOUS or not state.recoverable or self.lease is not None
                            or self.manual_epoch is not None and manual_epoch != self.manual_epoch):
                return None, state
            if not state.available or state.busy or self.velocity_deadline is not None:
                return None, state
            blocker = self._tracking_blocker()
            if blocker:
                return None, Snapshot(False, state.busy, state.stop_available, state.position, blocker, state.ranges)
            if recover and not self.recovery_confirmed:
                # Перед новой нейтралью подтверждаем остановку даже после перезапуска процесса.
                self.recover_stop_at = monotonic()
                self.condition.notify_all()
                return None, self.snapshot()
            self.lease, self.anchor = token_hex(16), state.position
            self.tracking_reason = None
            self.tracking_error = None
            self.recovery_confirmed = False
            if self.motion.velocity.mode == CONTINUOUS:
                self.tracking_deadline = monotonic() + TIMEOUT_MS / MS_PER_S
            return self.lease, state

    def tracking_state(self, lease, deadline=None, target=None):
        with self.condition:
            now = monotonic()
            self._expire_tracking(now)
            state = self.snapshot()
            if self.lease is not None and not state.available:
                self._disarm(CONNECTION_LOST if state.recoverable else FAILED, state.status)
            active = lease is not None and lease == self.lease
            if active:
                self._renew_tracking(deadline, now, target)
            return self.snapshot(), active, self.tracking_reason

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
            now = monotonic()
            self._expire_tracking(now)
            if operation.action != TRACK:
                self.manual_epoch = token_hex(16)
                self._disarm(STOPPED if operation.action == STOP else MANUAL_OVERRIDE)
            elif self.lease is None or operation.lease != self.lease:
                return Result(CANCELLED, MSG_CANCELLED)
            elif now >= operation.deadline:
                return Result(STALE, MSG_CANCELLED)
            if self.closed.is_set() or self.gate.blocked.is_set():
                return Result(UNAVAILABLE, MSG_AUTH if self.gate.blocked.is_set() else MSG_OFFLINE)
            stop = operation.action == STOP
            if not self._fresh() and not (stop and (self.active or self.pending or self.velocity_fault
                                                    or self.velocity_deadline is not None)):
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
            if operation.action == TRACK:
                self._renew_tracking(operation.deadline, now, operation.target)
            self.pending = operation
            self.condition.notify()
        if not operation.done.wait(REQUEST_WAIT_S):
            operation.cancelled.set()
            return Result(UNKNOWN, MSG_UNKNOWN)
        return operation.result

    def _observe(self):
        started = monotonic()
        position = self.client.status()
        observed_at = monotonic()
        with self.condition:
            if self.capabilities is None or not self.capabilities.contains(position):
                raise CameraError()
            if self.recovery_confirmed and self.position is not None and not matches(position, self.position):
                self.recovery_confirmed = False
            self.position, self.observed_at = position, observed_at
            self.status_latency_s = observed_at - started
        return position

    def _refresh(self):
        if self.capabilities is None:
            capabilities = self.client.capabilities()
            with self.condition:
                self.capabilities = capabilities
        current = self._observe()
        with self.condition:
            if self.velocity_fault:
                self.status = MSG_VELOCITY_FAULT
            elif self.velocity_deadline is not None:
                self.status = MSG_VELOCITY_ACCEPTED
            elif self.anchor is not None and not matches(current, self.anchor):
                self._disarm(FAILED, MSG_DRIFT)
                self.status = MSG_DRIFT
            else:
                self.status = MSG_READY

    def _set_status(self, status):
        with self.condition:
            self.status = status

    def _failed(self, error):
        with self.condition:
            self.capabilities = self.position = self.observed_at = None
            self.recovery_confirmed = False
            self.status = MSG_AUTH if self.gate.blocked.is_set() else MSG_OFFLINE
            if self.lease is not None:
                self._disarm(CONNECTION_LOST if isinstance(error, TransportError) and not self.gate.blocked.is_set()
                             else FAILED, self.status)
            elif self.tracking_reason in (CONNECTION_LOST, SOURCE_TIMEOUT) and not isinstance(error, TransportError):
                self._disarm(FAILED, self.status)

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

    def _stop_motion(self, operation):
        if self._cancelled(operation):
            return Result(CANCELLED, MSG_CANCELLED)
        try:
            if self.capabilities is not None and not self.capabilities.stop_supported:
                return Result(UNKNOWN, MSG_STOP_UNSUPPORTED)
            self.client.stop()
            self._set_status(MSG_ACCEPTED)
            if self.capabilities is None:
                capabilities = self.client.capabilities()
                with self.condition:
                    self.capabilities = capabilities
            return self._confirm(operation)
        except RejectedError:
            return Result(UNKNOWN, MSG_STOP_UNSUPPORTED)
        except CameraError as error:
            self._failed(error)
            return Result(UNKNOWN, MSG_UNKNOWN, retryable=isinstance(error, TransportError))

    def _halt_velocity(self, operation):
        result = self._stop_motion(operation)
        with self.condition:
            self.velocity.reset()
            self.velocity_deadline = None
            self.velocity_fault = not result.success
            self.recover_stop_at = None
            self.recovery_confirmed = result.success
            if self.velocity_fault:
                if result.retryable and not self.gate.blocked.is_set():
                    # Повторяется только нулевая команда после восстановления транспорта.
                    self.recover_stop_at = monotonic() + self.motion.reconnect_interval_s
                else:
                    self._disarm(FAILED, MSG_VELOCITY_FAULT)
                return Result(UNKNOWN, MSG_VELOCITY_FAULT)
            if self.lease is not None:
                self.anchor = result.position
        return result

    def _velocity_step(self, operation):
        config = self.motion.velocity
        try:
            next_send = None
            if self.velocity.last_at is not None:
                next_send = self.velocity.last_at + 1 / config.hz
                # GET занимает часть периода, а не добавляется к нему.
                operation.cancelled.wait(max(0, next_send - monotonic() - self.status_latency_s))
            if self._cancelled(operation):
                return Result(CANCELLED, MSG_CANCELLED)
            current = self._observe()
            if next_send is not None:
                operation.cancelled.wait(max(0, next_send - monotonic()))
            now = monotonic()
            with self.condition:
                self._expire_tracking(now)
                if self._cancelled(operation) or operation.lease != self.lease:
                    return Result(CANCELLED, MSG_CANCELLED)
                target, deadline = self.tracking_target, self.target_deadline
                if target is None or deadline is None or now >= deadline:
                    return Result(STALE, MSG_CANCELLED)
                if self.velocity_deadline is None and (self.anchor is None or not matches(current, self.anchor)):
                    return Result(UNKNOWN, MSG_DRIFT)
                blocker = self._tracking_blocker()
                if blocker:
                    return Result(UNKNOWN, blocker)
                if not self.velocity.observe(current, now):
                    return Result(UNKNOWN, self.velocity.error or MSG_VELOCITY_PROGRESS)
                speed = self.velocity.plan(current, target, self.capabilities.ranges, now)
                duration = int(min(config.pulse_ms, max(0, (deadline - now) * MS_PER_S)))
                if duration <= 0:
                    return Result(STALE, MSG_CANCELLED)
                stopping = not any(speed) and any(self.velocity.speed)
                if any(speed):
                    self.velocity.record(current, speed, now)
                    # Отмечаем движение до PUT: потерянный ответ не доказывает, что команда не исполнилась.
                    self.velocity_deadline = now + duration / MS_PER_S
                elif stopping:
                    self.velocity.record(current, speed, now)
                elif self.velocity.settled:
                    self.velocity_deadline = None
                    self.anchor = current
            if not any(speed):
                if stopping:
                    self.client.stop()
                    self.velocity.acknowledge(monotonic())
                reached = self.velocity.settled and all(
                    abs(actual - clamp(wanted, *limits)) <= config.tolerance_deg * NATIVE_SCALE
                    for actual, wanted, limits in zip(current.values(), target, self.capabilities.ranges))
                return (Result(CONFIRMED, MSG_CONFIRMED, current) if reached
                        else Result(ACCEPTED, MSG_VELOCITY_ACCEPTED, current))
            if self._cancelled(operation):
                return Result(CANCELLED, MSG_CANCELLED)
            self.client.momentary(*(value * direction for value, direction in zip(speed, config.directions)), duration)
            self.velocity.acknowledge(monotonic())
            return Result(ACCEPTED, MSG_VELOCITY_ACCEPTED, current)
        except (CameraError, ValueError) as error:
            self._failed(error)
            return Result(UNKNOWN, MSG_UNKNOWN)

    def _execute(self, operation):
        if self._cancelled(operation):
            return Result(CANCELLED, MSG_CANCELLED)
        if operation.action == STOP:
            if self.velocity_deadline is not None or self.velocity_fault or self.recover_stop_at is not None:
                return self._halt_velocity(operation)
            return self._stop_motion(operation)
        if self.velocity_fault:
            return Result(UNAVAILABLE, MSG_VELOCITY_FAULT)
        if operation.action == TRACK and self.motion.velocity.mode == CONTINUOUS:
            return self._velocity_step(operation)
        sent = acknowledged = False
        try:
            current = self._observe()  # Не используем сохранённое положение как исходную цель.
            if operation.action == TRACK:
                with self.condition:
                    if self._cancelled(operation) or operation.lease != self.lease:
                        return Result(CANCELLED, MSG_CANCELLED)
                    if self.anchor is None or not matches(current, self.anchor):
                        self._disarm(FAILED, MSG_DRIFT)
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
        except RejectedError as error:
            if acknowledged or not sent:
                self._failed(error)
                return Result(UNKNOWN, MSG_UNKNOWN) if acknowledged else Result(UNAVAILABLE, self.status)
            return Result(REJECTED, MSG_REJECTED)
        except (CameraError, ValueError) as error:
            self._failed(error)
            return Result(UNKNOWN, MSG_UNKNOWN) if sent else Result(UNAVAILABLE, self.status)

    def _run(self):
        next_refresh = monotonic()
        try:
            while not self.closed.is_set():
                with self.condition:
                    if self.closed.is_set():
                        break
                    now = monotonic()
                    self._expire_tracking(now)
                    retry_stop = (self.recover_stop_at is not None and now >= self.recover_stop_at
                                  and not self.gate.blocked.is_set())
                    halt = ((self.velocity_deadline is not None and self.lease is None or retry_stop)
                            and (self.pending is None or self.pending.action != STOP))
                    refresh_at = min(next_refresh, self.tracking_deadline) if self.tracking_deadline is not None else next_refresh
                    if self.recover_stop_at is not None and not self.gate.blocked.is_set():
                        refresh_at = min(refresh_at, self.recover_stop_at)
                    remaining = refresh_at - now
                    if not halt and self.pending is None and remaining > 0:
                        self.condition.wait(remaining)
                        continue
                    if halt:
                        operation = Operation(STOP)
                    else:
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
                            elif result.code == ACCEPTED:
                                if self.velocity_deadline is None:
                                    self.anchor = result.position
                            elif result.code != STALE:
                                self._disarm(FAILED, result.message)
                        self.active = None
                        operation.finish(result)
                    next_refresh = monotonic() + (self.motion.reconnect_interval_s if self.capabilities is None
                                                   else self.motion.idle_poll_s)
                    continue
                interval = self.motion.idle_poll_s
                if not self.gate.blocked.is_set():
                    try:
                        self._refresh()
                    except CameraError as error:
                        self._failed(error)
                        if isinstance(error, TransportError):
                            interval = self.motion.reconnect_interval_s
                next_refresh = monotonic() + interval
        finally:
            if self.velocity_deadline is not None:
                try:
                    self.client.stop()
                except CameraError:
                    pass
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
