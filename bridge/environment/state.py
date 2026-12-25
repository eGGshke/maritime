from dataclasses import dataclass, field
from threading import Lock
from time import monotonic_ns

from bridge import SIM_TIME_FIELD, STATUS_FIELD
from bridge.config.environment import finite_number
from bridge.simulation import AGE_FIELD, FRESH_FIELD, NS_PER_MS
from bridge.environment import (
    BASELINE_FIELD, FACTORS_FIELD, IDLE, INVALID_CHANNEL,
    INVALID_STATUS, INVALID_VALUES, NOT_OBSERVED,
    OBSERVATION_CHANNELS, OBSERVATION_INCOMPLETE,
    OBSERVATION_REASON_FIELD, OBSERVED_FIELD, OPERATION_ID_FIELD,
    PENDING, PRIMARY, REASON_FIELD, REQUESTED_FIELD, SESSION_ID_FIELD,
    SOURCE_FIELD, TARGET_FIELDS, TARGETS, TERMINAL_STATUSES, WAVES,
)

@dataclass(frozen=True, slots=True)
class Observation:
    values: dict | None = None
    source: str | None = None
    received_ns: int | None = None
    reason: str | None = NOT_OBSERVED


@dataclass(slots=True)
class FactorState:
    baseline: dict | None = None
    requested: dict | None = None
    observations: dict[str, Observation] = field(default_factory=dict)
    operation_id: str | None = None
    status: str = IDLE
    reason: str | None = None

def prepare_values(target, values, *, allow_missing=False):
    if values is None and allow_missing:
        return None

    fields = TARGET_FIELDS[target]

    if not isinstance(values, dict) or not values.keys() <= set(fields):
        raise ValueError(INVALID_VALUES)

    result = {key: values.get(key) for key in fields}

    for value in result.values():
        if value is None and allow_missing:
            continue

        if not finite_number(value):
            raise ValueError(INVALID_VALUES)

    return result

class EnvironmentState:
    def __init__(self, session_id, *, clock_ns=monotonic_ns):
        self._session_id = session_id
        self._clock_ns = clock_ns
        self._lock = Lock()
        self._factors = {
            target: FactorState() for target in TARGETS
        }

    def set_baseline(self, target, values):
        values = prepare_values(target, values)

        with self._lock:
            factor = self._factors[target]

            if factor.baseline is not None:
                return False

            factor.baseline = values
            return True

    def baseline(self, target):
        with self._lock:
            values = self._factors[target].baseline
            return dict(values) if values is not None else None

    def begin(self, target, operation_id, values):
        values = prepare_values(target, values)

        with self._lock:
            factor = self._factors[target]

            if factor.baseline is None or factor.status == PENDING:
                return False

            factor.requested = values
            factor.operation_id = operation_id
            factor.status = PENDING
            factor.reason = None

            return True

    def observe(
            self,
            target,
            values,
            source,
            *,
            channel=PRIMARY,
            reason=None,
            operation_id=None,
    ):
        if channel not in OBSERVATION_CHANNELS[target]:
            raise ValueError(INVALID_CHANNEL)

        values = prepare_values(target, values, allow_missing=True)

        if values is not None and all(value is None for value in values.values()):
            values = None

        if reason is None:
            if values is None:
                reason = NOT_OBSERVED
            elif any(value is None for value in values.values()):
                reason = OBSERVATION_INCOMPLETE

        with self._lock:
            factor = self._factors[target]

            if operation_id is not None:
                if factor.operation_id != operation_id or factor.status != PENDING:
                    return False

            received_ns = self._clock_ns() if values is not None else None

            factor.observations[channel] = Observation(
                values, source, received_ns, reason
            )

            return True

    def finish(self, target, operation_id, status, reason=None):
        if status not in TERMINAL_STATUSES:
            raise ValueError(INVALID_STATUS)

        with self._lock:
            factor = self._factors[target]

            if factor.operation_id != operation_id or factor.status != PENDING:
                return False

            factor.status = status
            factor.reason = reason

            return True

    @staticmethod
    def _observation_snapshot(observation, captured_ns):
        age_ms = None

        if observation.received_ns is not None:
            age_ms = (captured_ns - observation.received_ns) // NS_PER_MS

        return {
            OBSERVED_FIELD: dict(observation.values)
            if observation.values is not None else None,
            SOURCE_FIELD: observation.source,
            AGE_FIELD: age_ms,
            OBSERVATION_REASON_FIELD: observation.reason,
        }

    def _factor_snapshot(self, target, factor, captured_ns):
        result = {
            BASELINE_FIELD: dict(factor.baseline)
            if factor.baseline is not None else None,
            REQUESTED_FIELD: dict(factor.requested)
            if factor.requested is not None else None,
            OPERATION_ID_FIELD: factor.operation_id,
            STATUS_FIELD: factor.status,
            REASON_FIELD: factor.reason,
        }

        observations = {
            channel: self._observation_snapshot(
                factor.observations.get(channel, Observation()),
                captured_ns,
            )
            for channel in OBSERVATION_CHANNELS[target]
        }

        if target == WAVES:
            for name in (
                    OBSERVED_FIELD, SOURCE_FIELD, AGE_FIELD,
                    OBSERVATION_REASON_FIELD,
            ):
                result[name] = {
                    channel: row[name]
                    for channel, row in observations.items()
                }
        else:
            result.update(observations[PRIMARY])

        return result

    def snapshot(self, world):
        with self._lock:
            captured_ns = self._clock_ns()

            return {
                SESSION_ID_FIELD: self._session_id,
                SIM_TIME_FIELD: world.get(SIM_TIME_FIELD),
                FRESH_FIELD: world.get(FRESH_FIELD, False),
                FACTORS_FIELD: {
                    target: self._factor_snapshot(target, factor, captured_ns)
                    for target, factor in self._factors.items()
                },
            }
