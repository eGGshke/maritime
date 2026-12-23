import time
from threading import Lock

from bridge.simulation import (
    AGE_FIELD,
    FRESH_FIELD,
    FRESH_LIMIT_NS,
    ITERATIONS_FIELD,
    NS_PER_MS,
    NS_PER_SECOND,
    PAUSED_FIELD,
    SIM_TIME_FIELD,
    STABLE_PAUSE_FIELD,
    STATUS_FIELD,
    WAITING,
)


class SimulationState:
    def __init__(self):
        self._lock = Lock()
        self._sample: tuple[bool, int, int] | None = None
        self._received_ns: int = 0
        self._pause_pair: bool = False

    def update(self, paused, iterations, sim_time_ns) -> None:
        sample = (paused, iterations, sim_time_ns)

        with self._lock:
            now_ns = time.monotonic_ns()

            self._pause_pair = (
                    paused
                    and self._sample == sample
                    and now_ns - self._received_ns <= FRESH_LIMIT_NS
            )

            self._sample = sample
            self._received_ns = now_ns

    def snapshot(self) -> dict:
        with self._lock:
            if self._sample is None:
                return {
                    STATUS_FIELD: WAITING,
                    FRESH_FIELD: False,
                }

            paused, iterations, sim_time_ns = self._sample

            age_ns = time.monotonic_ns() - self._received_ns
            pause_pair = self._pause_pair

        fresh = age_ns <= FRESH_LIMIT_NS

        return {
            PAUSED_FIELD: paused,
            ITERATIONS_FIELD: iterations,
            SIM_TIME_FIELD: sim_time_ns / NS_PER_SECOND,
            AGE_FIELD: age_ns // NS_PER_MS,
            FRESH_FIELD: fresh,
            STABLE_PAUSE_FIELD: pause_pair and fresh,
        }
