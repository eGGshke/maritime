from dataclasses import dataclass
from math import isfinite
from threading import Lock
from time import monotonic_ns

from bridge.engine import (
    FAULT, RUNNING, STARTING, STOPPED, STOPPING,
    TRANSITION_LIMIT_NS, UNKNOWN,
    VELOCITY_FRESH_LIMIT_NS, ZERO_SPEED_RAD_S,
)


@dataclass(frozen=True, slots=True)
class EngineSample:
    value: float
    received_ns: int
    sim_ns: int | None = None


@dataclass(frozen=True, slots=True)
class EngineSnapshot:
    thrust: EngineSample | None
    velocity: EngineSample | None
    captured_ns: int


class EngineState:
    def __init__(self):
        self._lock = Lock()
        self._thrust: EngineSample | None = None
        self._velocity: EngineSample | None = None


    def update_thrust(self, value):
        with self._lock:
            self._thrust = EngineSample(value, monotonic_ns()) if isfinite(value) else None

    def update_velocity(self, value, sim_ns):
        with self._lock:
            self._velocity = EngineSample(value, monotonic_ns(), sim_ns) if isfinite(value) else None

    def snapshot(self):
        with self._lock:
            return EngineSnapshot(self._thrust, self._velocity, monotonic_ns())


def classify_state(snapshot, requested_running, requested_changed_ns):
    velocity = snapshot.velocity

    if velocity is None:
        return UNKNOWN

    if snapshot.captured_ns - velocity.received_ns > VELOCITY_FRESH_LIMIT_NS:
        return UNKNOWN

    rotating = abs(velocity.value) > ZERO_SPEED_RAD_S

    if velocity.received_ns >= requested_changed_ns:
        if requested_running == rotating:
            return RUNNING if rotating else STOPPED

    if snapshot.captured_ns - requested_changed_ns <= TRANSITION_LIMIT_NS:
        return STARTING if requested_running else STOPPING

    return FAULT
