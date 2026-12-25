import math
from collections import deque
from statistics import fmean, pstdev
from threading import Lock

from bridge.metrics import (
    DISTANCE_FIELD, DX_FIELD, DY_FIELD, ENGINES_FIELD, ENGINE_HISTORY_FIELD,
    GAP_SECONDS, INVALID_POSE, MIN_QUATERNION_NORM, MISSING_FRACTION, METRICS_TOPIC,
    NOT_ENOUGH, PITCH_FIELD, PITCH_MEAN, PITCH_RMS, REASON_FIELD, ROLL_FIELD,
    ROLL_MEAN, ROLL_RMS, SAMPLES_FIELD, SAMPLE_SECONDS, SIM_TIME_FIELD,
    SPEED_FIELD, TIME_GAP, TIME_RESET, VALID_FIELD, WINDOW_END, WINDOW_FIELD,
    WINDOW_SECONDS, WINDOW_START, X_FIELD, Y_FIELD, YAW_FIELD, Z_FIELD,
)
from bridge.telemetry import ACTUAL_FIELD, REQUESTED_FIELD


def euler_degrees(x, y, z, w):
    if not all(math.isfinite(value) for value in (x, y, z, w)):
        return None
    norm = math.hypot(x, y, z, w)
    if norm <= MIN_QUATERNION_NORM:
        return None
    x, y, z, w = (value / norm for value in (x, y, z, w))
    roll = math.atan2(2 * (w * x + y * z), 1 - 2 * (x * x + y * y))
    pitch = math.asin(max(-1, min(1, 2 * (w * y - z * x))))
    yaw = math.atan2(2 * (w * z + x * y), 1 - 2 * (y * y + z * z))
    return tuple(map(math.degrees, (roll, pitch, yaw)))


class EnvironmentMetrics:
    def __init__(self, *, window_seconds=WINDOW_SECONDS, engine_state=lambda: {}):
        self._window = window_seconds
        self._engine_state = engine_state
        self._samples = deque()
        self._lock = Lock()

    def update(self, sim_s, position, quaternion):
        angles = euler_degrees(*quaternion)
        engines = self._engine_state()
        result = {SIM_TIME_FIELD: sim_s, VALID_FIELD: False, REASON_FIELD: NOT_ENOUGH,
                  WINDOW_FIELD: None, ENGINES_FIELD: engines,
                  X_FIELD: None, Y_FIELD: None, Z_FIELD: None, ROLL_FIELD: None, PITCH_FIELD: None, YAW_FIELD: None}
        with self._lock:
            if not math.isfinite(sim_s) or not all(map(math.isfinite, position)) or angles is None:
                self._samples.clear()
                result[REASON_FIELD] = INVALID_POSE
                return result
            x, y, z = position
            roll, pitch, yaw = angles
            result.update({X_FIELD: x, Y_FIELD: y, Z_FIELD: z, ROLL_FIELD: roll,
                           PITCH_FIELD: pitch, YAW_FIELD: yaw})
            if self._samples:
                dt = sim_s - self._samples[-1][0]
                if dt == 0:
                    return result
                if dt < 0 or dt > GAP_SECONDS:
                    self._samples.clear()
                    result[REASON_FIELD] = TIME_RESET if dt < 0 else TIME_GAP
            stopped = bool(engines) and all(row.get(REQUESTED_FIELD) is False and row.get(ACTUAL_FIELD) is False
                                            for row in engines.values())
            self._samples.append((sim_s, x, y, roll, pitch, stopped))
            while len(self._samples) > 1 and self._samples[0][0] < sim_s - self._window:
                self._samples.popleft()
            if len(self._samples) < 2:
                return result
            start = self._samples[0]
            elapsed = sim_s - start[0]
            if elapsed <= 0:
                return result
            dx, dy = x - start[1], y - start[2]
            distance = math.hypot(dx, dy)
            rolls = [sample[3] for sample in self._samples]
            pitches = [sample[4] for sample in self._samples]
            expected = max(1, round(elapsed / SAMPLE_SECONDS) + 1)
            result.update({VALID_FIELD: True, REASON_FIELD: None, WINDOW_FIELD: {
                WINDOW_START: start[0], WINDOW_END: sim_s, SAMPLES_FIELD: len(self._samples),
                MISSING_FRACTION: max(0.0, 1 - len(self._samples) / expected),
                DX_FIELD: dx, DY_FIELD: dy, DISTANCE_FIELD: distance, SPEED_FIELD: distance / elapsed,
                ROLL_MEAN: fmean(rolls), PITCH_MEAN: fmean(pitches), ROLL_RMS: pstdev(rolls),
                PITCH_RMS: pstdev(pitches), ENGINE_HISTORY_FIELD: all(sample[5] for sample in self._samples),
            }})
            return result
