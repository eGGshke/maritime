from concurrent.futures import Future
from dataclasses import asdict
from math import inf
from threading import RLock, Thread
from time import monotonic

from . import (
    ACCEPTED, ACTION, ACTIVE, AGE_MS, ARM, AVAILABLE, BUSY, CAMERA_SOCKET, CODE, CONFIRMED, DEADLINE, ENABLE, HEAD_TRACKING,
    HOLD, LEASE, LIMIT, MANUAL, MANUAL_OVERRIDE, MOVE_TIMEOUT_S, MSG_CENTER, MSG_HOLD, MSG_INVALID_COMMAND,
    MSG_LOST, MSG_MANUAL, MSG_OVERRIDE, MSG_TIMEOUT, MSG_TRACK, MSG_UNCONFIRMED, MSG_WAIT_CAMERA, MSG_WAIT_HEAD,
    POSITION, RANGES, REASON, RECENTER, RELEASE, STALE, STATE_INTERVAL_S, STATUS, TARGET, TRACK,
    MODE, MS_PER_S, OK, ORIENTATION, REJECTED, MOTION_MODE, ABSOLUTE_MODE, CONTINUOUS_MODE, CONTROL_HZ, PULSE_MS,
    PITCH_AXIS, NEUTRAL_ORIENTATION, NEUTRAL_POSITION, MSG_CONTROL_RATE, TRACKING_ERROR, LAST_POSITION, LAST_TARGET,
)
from .filter import Calibration
from .ipc import IPCError, request


class Camera:
    def __init__(self, path=CAMERA_SOCKET):
        self.path = path

    def arm(self):
        return request(self.path, {ACTION: ARM})

    def state(self, lease, deadline=None):
        data = {ACTION: STATUS, LEASE: lease}
        if deadline is not None:
            data[DEADLINE] = deadline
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

    def _switch(self, mode, reason):
        lease = self.lease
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

    def _calibrate(self, tracking):
        if self.flight is not None and not self.flight.done():
            self._switch(HOLD, MSG_WAIT_CAMERA)
            return False
        head = self._head()
        if head is None:
            self._switch(HOLD, MSG_WAIT_HEAD)
            return False
        self._switch(HOLD if tracking else self.mode, MSG_WAIT_CAMERA)
        try:
            state = self.camera.arm()
            self.lease = state.get(LEASE)
            head = self._head()
            if not self.lease or not state.get(AVAILABLE) or state.get(BUSY) or head is None:
                self._switch(HOLD, MSG_WAIT_HEAD if head is None else state.get(STATUS, MSG_WAIT_CAMERA))
                return False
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
            if tracking:
                self.mode, self.reason = HEAD_TRACKING, MSG_TRACK
            else:
                lease = self.lease
                self.lease = None
                self.camera.release(lease)
                self.reason = MSG_CENTER
            return True
        except (IPCError, KeyError, TypeError, ValueError):
            self._switch(HOLD, MSG_LOST)
            return False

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
                    self._switch(HOLD, MSG_TIMEOUT)
                    return False
                state = self.camera.state(self.lease, head.received_at + self.config.timeout)
            else:
                state = self.camera.state(self.lease)
            if not state.get(ACTIVE) or not state.get(AVAILABLE):
                if state.get(POSITION) is not None:
                    self.position = tuple(state[POSITION])
                manual = state.get(REASON) == MANUAL_OVERRIDE
                self._switch(MANUAL if manual else HOLD, MSG_OVERRIDE if manual else state.get(TRACKING_ERROR) or MSG_LOST)
                return False
            self.position = tuple(state[POSITION])
            return not state.get(BUSY)
        except (IPCError, KeyError, TypeError, ValueError):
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
                self._switch(HOLD, MSG_TIMEOUT)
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
                            self._switch(HOLD, MSG_UNCONFIRMED)
            if self.mode != HEAD_TRACKING:
                return
            now = self.clock()
            ready = True
            if now - self.last_state >= STATE_INTERVAL_S:
                self.last_state = now
                ready = self._check_camera()
            if self.mode != HEAD_TRACKING:
                return
            head = self._head()
            if head is None:
                self._switch(HOLD, MSG_TIMEOUT)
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
