from concurrent.futures import Future
from dataclasses import asdict
from math import inf
from threading import RLock, Thread
from time import monotonic

from . import (
    ACCEPTED, ACTION, ACTIVE, AGE_MS, ARM, AVAILABLE, BUSY, CAMERA_SOCKET, CODE, CONFIRMED, DEADLINE, ENABLE, HEAD_TRACKING,
    HOLD, LEASE, LIMIT, MANUAL, MANUAL_OVERRIDE, MOVE_TIMEOUT_S, MSG_CENTER, MSG_HOLD, MSG_INVALID_COMMAND,
    MSG_LOST, MSG_MANUAL, MSG_OVERRIDE, MSG_TIMEOUT, MSG_TRACK, MSG_UNCONFIRMED, MSG_WAIT_CAMERA, MSG_WAIT_HEAD,
    POSITION, RANGES, REASON, RECENTER, RELEASE, STALE, STATUS, TARGET, TRACK,
    MODE, MS_PER_S, OK, ORIENTATION, REJECTED, MOTION_MODE, ABSOLUTE_MODE, CONTINUOUS_MODE, CONTROL_HZ, PULSE_MS,
    PITCH_AXIS, NEUTRAL_ORIENTATION, NEUTRAL_POSITION, MSG_CONTROL_RATE, TRACKING_ERROR, LAST_POSITION, LAST_TARGET,
    MANUAL_EPOCH, RECOVER, RECOVERABLE, RECOVERING, MSG_RECOVERED, MSG_RECOVER_BLOCKED, STOPPED,
)
from .filter import Calibration
from .ipc import IPCError, request


class Camera:
    def __init__(self, path=CAMERA_SOCKET):
        self.path = path

    def arm(self, recover=False, manual_epoch=None):
        return request(self.path, {ACTION: ARM, RECOVER: recover, MANUAL_EPOCH: manual_epoch})

    def state(self, lease, deadline=None, target=None):
        data = {ACTION: STATUS, LEASE: lease}
        if deadline is not None:
            data[DEADLINE] = deadline
        if target is not None:
            data[TARGET] = target
        return request(self.path, data)

    def release(self, lease):
        request(self.path, {ACTION: RELEASE, LEASE: lease})

    def track(self, lease, target, deadline):
        return request(self.path, {ACTION: TRACK, LEASE: lease, TARGET: target, DEADLINE: deadline}, MOVE_TIMEOUT_S)


class Controller:
    """Только одна цель в работе; контроль свежести независим от задержки ISAPI."""
    def __init__(self, config, latest, camera, clock=monotonic):
        self.config, self.latest, self.camera, self.clock = config, latest, camera, clock
        self.lock = RLock()
        self.mode, self.reason = MANUAL, MSG_MANUAL
        self.lease = self.calibration = self.position = self.target = None
        self.last_position = self.last_target = None
        self.flight = None
        self.last_sent = self.last_state = -inf
        self.motion_mode, self.control_hz = ABSOLUTE_MODE, config.max_hz
        self.manual_epoch = self.recovery_lease = None
        self.recovering = False
        self.retry_at = -inf

    def _switch(self, mode, reason, recover=False):
        lease = self.lease or self.recovery_lease
        self.recovering = (recover and self.config.auto_reconnect and self.motion_mode == CONTINUOUS_MODE
                           and (self.mode == HEAD_TRACKING or self.recovering))
        self.recovery_lease = lease if self.recovering else None
        self.retry_at = self.clock() + self.config.reconnect_interval_s
        self.mode, self.reason = mode, reason
        if self.position is not None:
            self.last_position = self.position
        if self.target is not None:
            self.last_target = self.target
        self.lease = self.calibration = self.position = self.target = None
        if lease is not None:
            try:
                self.camera.release(lease)
            except IPCError:
                # Deadline у уже переданной цели всё равно ограничивает её свежесть.
                pass

    def _head(self):
        return self.latest.fresh(self.config.timeout)

    def _calibrate(self, tracking, recovered=False):
        if self.flight is not None and not self.flight.done():
            if not recovered:
                self._switch(HOLD, MSG_WAIT_CAMERA)
            return False
        head = self._head()
        if head is None:
            if not recovered:
                self._switch(HOLD, MSG_WAIT_HEAD)
            return False
        if not recovered:
            self._switch(HOLD if tracking else self.mode, MSG_WAIT_CAMERA)
        try:
            state = self.camera.arm(recover=True, manual_epoch=self.manual_epoch) if recovered else self.camera.arm()
            self.lease = state.get(LEASE)
            head = self._head()
            if not self.lease or not state.get(AVAILABLE) or state.get(BUSY) or head is None:
                if recovered and not self.lease:
                    if not state.get(RECOVERABLE) or self._manual_changed(state):
                        self._switch(HOLD, state.get(TRACKING_ERROR) or MSG_RECOVER_BLOCKED)
                else:
                    self._switch(HOLD, MSG_WAIT_HEAD if head is None else state.get(STATUS, MSG_WAIT_CAMERA),
                                 recover=recovered)
                return False
            self.manual_epoch = state.get(MANUAL_EPOCH)
            self.motion_mode = state.get(MOTION_MODE, ABSOLUTE_MODE)
            self.control_hz = self.config.max_hz
            if self.motion_mode == CONTINUOUS_MODE:
                self.control_hz = min(self.config.max_hz, float(state[CONTROL_HZ]))
            if self.motion_mode == CONTINUOUS_MODE and (
                    not 0 < self.control_hz or 1 / self.control_hz >= min(self.config.timeout, state[PULSE_MS] / MS_PER_S)):
                self._switch(HOLD, MSG_CONTROL_RATE)
                return False
            self.position = tuple(state[POSITION])
            self.calibration = Calibration(self.config, head, self.position, state[RANGES], self.clock)
            self.target = self.position[:2]
            self.last_state = self.clock()
            self.last_sent = -inf
            self.recovering = False
            self.recovery_lease = None
            if tracking:
                self.mode, self.reason = HEAD_TRACKING, MSG_RECOVERED if recovered else MSG_TRACK
            else:
                lease = self.lease
                self.lease = None
                self.camera.release(lease)
                self.reason = MSG_CENTER
            return True
        except IPCError:
            if not recovered:
                self._switch(HOLD, MSG_LOST)
            return False
        except (KeyError, TypeError, ValueError):
            self._switch(HOLD, MSG_LOST)
            return False

    def _manual_changed(self, state):
        epoch = state.get(MANUAL_EPOCH)
        return epoch is not None and epoch != self.manual_epoch

    def _recover(self):
        if (not self.recovering or self.clock() < self.retry_at or self._head() is None
                or self.flight is not None and not self.flight.done()):
            return
        self.retry_at = self.clock() + self.config.reconnect_interval_s
        try:
            state = self.camera.state(self.recovery_lease)
            if self._manual_changed(state) or state.get(REASON) in (MANUAL_OVERRIDE, STOPPED):
                manual = state.get(REASON) == MANUAL_OVERRIDE
                self._switch(MANUAL if manual else HOLD, MSG_OVERRIDE if manual else MSG_HOLD)
            elif not state.get(RECOVERABLE):
                self._switch(HOLD, state.get(TRACKING_ERROR) or MSG_RECOVER_BLOCKED)
            elif state.get(ACTIVE):
                self.camera.release(self.recovery_lease)
            elif state.get(AVAILABLE) and not state.get(BUSY):
                self._calibrate(True, recovered=True)
        except IPCError:
            pass

    def command(self, action):
        with self.lock:
            ok = True
            if action == ENABLE:
                ok = self._calibrate(True)
            elif action == RECENTER:
                ok = self._calibrate(self.mode == HEAD_TRACKING)
                if ok:
                    self.reason = MSG_CENTER
            elif action == HOLD.lower():
                self._switch(HOLD, MSG_HOLD)
            elif action == MANUAL.lower():
                self._switch(MANUAL, MSG_MANUAL)
            elif action != STATUS:
                return {OK: False, REASON: MSG_INVALID_COMMAND}
            return {OK: ok, **self.status()}

    def status(self):
        with self.lock:
            packet, accepted, rejected = self.latest.snapshot()
            return {MODE: self.mode, REASON: self.reason, ORIENTATION: asdict(packet) if packet else None,
                    AGE_MS: round(MS_PER_S * (self.clock() - packet.received_at)) if packet else None,
                    ACCEPTED: accepted, REJECTED: rejected, POSITION: self.position, TARGET: self.target,
                    LAST_POSITION: self.last_position, LAST_TARGET: self.last_target,
                    RECOVERING: self.recovering,
                    BUSY: self.flight is not None and not self.flight.done(), PITCH_AXIS: self.config.pitch_axis,
                    MOTION_MODE: self.motion_mode, CONTROL_HZ: self.control_hz,
                    NEUTRAL_ORIENTATION: asdict(self.calibration.head) if self.calibration else None,
                    NEUTRAL_POSITION: self.calibration.position if self.calibration else None,
                    RANGES: self.calibration.ranges if self.calibration else None}

    def _check_camera(self):
        try:
            if self.motion_mode == CONTINUOUS_MODE:
                head = self._head()
                if head is None:
                    self._switch(HOLD, MSG_TIMEOUT, recover=True)
                    return False
                self.target = self.calibration.target(head)
                state = self.camera.state(self.lease, head.received_at + self.config.timeout, self.target)
            else:
                state = self.camera.state(self.lease)
            if not state.get(ACTIVE) or not state.get(AVAILABLE):
                if state.get(POSITION) is not None:
                    self.position = tuple(state[POSITION])
                manual = state.get(REASON) == MANUAL_OVERRIDE
                self._switch(MANUAL if manual else HOLD, MSG_OVERRIDE if manual else state.get(TRACKING_ERROR) or MSG_LOST,
                             recover=state.get(RECOVERABLE) is True and not manual and state.get(REASON) != STOPPED)
                return False
            self.position = tuple(state[POSITION])
            return not state.get(BUSY)
        except IPCError:
            self._switch(HOLD, MSG_LOST, recover=True)
            return False
        except (KeyError, TypeError, ValueError):
            self._switch(HOLD, MSG_LOST)
            return False

    def _send(self, head, target):
        lease, deadline = self.lease, head.received_at + self.config.timeout
        future = Future()
        self.flight = future

        def run():
            try:
                future.set_result((lease, self.camera.track(lease, target, deadline)))
            except Exception:
                # Ошибку транспорта не повторяем и не печатаем содержимое запроса.
                future.set_result((lease, {CODE: None}))

        self.last_sent = self.clock()
        Thread(target=run, daemon=True).start()

    def tick(self):
        with self.lock:
            if self.mode == HEAD_TRACKING and self._head() is None:
                self._switch(HOLD, MSG_TIMEOUT, recover=True)
            if self.flight is not None and self.flight.done():
                lease, result = self.flight.result()
                self.flight = None
                if self.mode == HEAD_TRACKING and lease == self.lease:
                    if result.get(CODE) in (CONFIRMED, LIMIT) or (
                            self.motion_mode == CONTINUOUS_MODE and result.get(CODE) == ACCEPTED):
                        self.position = tuple(result[POSITION])
                    elif result.get(CODE) != STALE:
                        # Выясняем, не была ли отмена вызвана ручной командой.
                        self._check_camera()
                        if self.mode == HEAD_TRACKING:
                            self._switch(HOLD, MSG_LOST if result.get(CODE) is None else MSG_UNCONFIRMED,
                                         recover=result.get(CODE) is None)
            if self.mode != HEAD_TRACKING:
                self._recover()
                return
            now = self.clock()
            ready = True
            if now - self.last_state >= self.config.state_interval_s:
                self.last_state = now
                ready = self._check_camera()
            if self.mode != HEAD_TRACKING:
                return
            head = self._head()
            if head is None:
                self._switch(HOLD, MSG_TIMEOUT, recover=True)
                return
            self.target = self.calibration.target(head)
            small_delta = all(abs(a - b) <= self.config.min_delta for a, b in zip(self.position, self.target))
            if (not ready or self.flight is not None or self.clock() - self.last_sent < 1 / self.control_hz
                    or self.motion_mode != CONTINUOUS_MODE and small_delta):
                return
            self._send(head, self.target)

    def close(self):
        with self.lock:
            self._switch(HOLD, MSG_HOLD)
