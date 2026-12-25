from bridge.recording.session import record_event
from bridge.environment import EVENTS_TOPIC
import logging
from collections import deque
from dataclasses import replace
from threading import Lock
from time import monotonic_ns
from uuid import uuid4

from bridge import SIM_TIME_FIELD
from bridge.simulation import FRESH_FIELD, PAUSED_FIELD, NS_PER_MS
from bridge.environment import (
    ACCEPTED, ACTION_FIELD, ADAPTER_CLOSE_ERROR, ADAPTER_ERROR,
    ADAPTER_ERROR_LOG, BASELINE_UNKNOWN, BUSY, CANCEL_FAILED,
    CLIENT_ID_FIELD, CONFIRMED, CONTROLLER_CLOSED, FAILED,
    INVALID_STATUS, LATENCY_MS_FIELD, MISSING_CONFIRMATION,
    NO_ADAPTER, OBSERVATION_CHANNELS, OPERATION_BUSY,
    OPERATION_ID_FIELD, OPERATION_TIMEOUT, OPERATION_TIMEOUT_NS,
    PAUSED, REASON_FIELD, RECEIVED_MS_FIELD, REJECTED, RESET,
    RESULT_FIELD, SESSION_ID_FIELD, STALE, TARGET_FIELD,
    TARGET_FIELDS, TERMINAL_STATUSES, UNKNOWN, UNSUPPORTED,
    UNVERIFIED, VALUES_FIELD, WORLD_PAUSED, WORLD_STALE,
)
from bridge.environment.adapter import EnvironmentOperation
from bridge.environment.control_service import EnvironmentReply

class EnvironmentController:
    def __init__(
            self,
            session_id,
            world,
            state,
            adapters,
            *,
            timeout_ns=OPERATION_TIMEOUT_NS,
            clock_ns=monotonic_ns,
    ):
        self._session_id = session_id
        self._world = world
        self._state = state
        self._adapters = dict(adapters)
        self._timeout_ns = timeout_ns
        self._clock_ns = clock_ns
        self._started_ns = clock_ns()

        self._lock = Lock()
        self._events = deque()
        self._active = None
        self._dispatched = False
        self._closed = False
        self._blocked = False
        self._logger = logging.getLogger(__name__)

    @staticmethod
    def _world_denial(world):
        if not world.get(FRESH_FIELD, False):
            return STALE, WORLD_STALE

        if world.get(PAUSED_FIELD, True):
            return PAUSED, WORLD_PAUSED

        return None

    def _reject(self, operation, world, result, reason):
        self._record(operation, result, reason, world)
        return EnvironmentReply(result, reason=reason)

    def command(self, client_id, target, action, values):
        with self._lock:
            now_ns = self._clock_ns()
            world = self._world.snapshot()

            operation = EnvironmentOperation(
                client_id=client_id,
                target=target,
                action=action,
                values=dict(values) if values is not None else None,
                received_ns=now_ns,
                deadline_ns=now_ns + self._timeout_ns,
            )

            if self._closed:
                return self._reject(operation, world, REJECTED, CONTROLLER_CLOSED)

            if self._blocked:
                return self._reject(operation, world, UNSUPPORTED, CANCEL_FAILED)

            denial = self._world_denial(world)

            if denial is not None:
                return self._reject(operation, world, *denial)

            if self._active is not None:
                return self._reject(operation, world, BUSY, OPERATION_BUSY)

            if target not in self._adapters:
                return self._reject(operation, world, UNSUPPORTED, NO_ADAPTER)

            baseline = self._state.baseline(target)

            if baseline is None:
                return self._reject(operation, world, UNSUPPORTED, BASELINE_UNKNOWN)

            operation = replace(
                operation,
                operation_id=str(uuid4()),
                values=baseline if action == RESET else operation.values,
            )

            if not self._state.begin(target, operation.operation_id, operation.values):
                rejected = replace(operation, operation_id=None)
                return self._reject(rejected, world, BUSY, OPERATION_BUSY)

            self._active = operation
            self._dispatched = False

            self._record(operation, ACCEPTED, None, world)

            return EnvironmentReply(ACCEPTED, operation.operation_id)

    def _abort_reason(self, operation, world):
        if self._clock_ns() >= operation.deadline_ns:
            return OPERATION_TIMEOUT

        denial = self._world_denial(world)

        return denial[1] if denial is not None else None

    def tick(self):
        with self._lock:
            operation = self._active
            dispatched = self._dispatched

        if operation is None:
            return

        adapter = self._adapters[operation.target]
        world = self._world.snapshot()
        reason = self._abort_reason(operation, world)

        if reason is not None:
            self._abort(operation, adapter, dispatched, reason, world)
            return

        try:
            if not dispatched:
                with self._lock:
                    self._dispatched = True

                adapter.start(operation)
                return

            result = adapter.poll(operation.operation_id)

            if result is None or result.operation_id != operation.operation_id:
                return

            world = self._world.snapshot()
            reason = self._abort_reason(operation, world)

            if reason is not None:
                self._abort(operation, adapter, True, reason, world)
                return

            self._apply_result(operation, result, world)

        except Exception:
            self._logger.exception(ADAPTER_ERROR_LOG, operation.target, operation.operation_id)
            self._abort(operation, adapter, True, ADAPTER_ERROR, world)

    def _apply_result(self, operation, result, world):
        if result.status not in TERMINAL_STATUSES:
            raise ValueError(INVALID_STATUS)

        confirmed_channels = set()

        observations = {
            item.channel: item for item in result.observations
        }

        for item in observations.values():
            self._state.observe(
                operation.target,
                item.values,
                item.source,
                channel=item.channel,
                reason=item.reason,
                operation_id=operation.operation_id,
            )

            if (
                    item.source
                    and item.values is not None
                    and item.values.keys() == set(TARGET_FIELDS[operation.target])
                    and all(value is not None for value in item.values.values())
            ):
                confirmed_channels.add(item.channel)

        status = result.status
        reason = result.reason

        if status == CONFIRMED:
            if confirmed_channels != set(OBSERVATION_CHANNELS[operation.target]):
                status = UNVERIFIED
                reason = MISSING_CONFIRMATION

        self._finish(operation, status, reason, world)

    def _finish(self, operation, status, reason, world):
        with self._lock:
            if self._active is not operation:
                return

            self._state.finish(
                operation.target, operation.operation_id, status, reason
            )

            self._active = None
            self._dispatched = False

            self._record(operation, status, reason, world)

    def _abort(self, operation, adapter, dispatched, reason, world):
        if dispatched:
            try:
                adapter.cancel(operation.operation_id)
            except Exception:
                self._logger.exception(
                    ADAPTER_ERROR_LOG, operation.target, operation.operation_id
                )
                with self._lock:
                    self._blocked = True

        status = UNKNOWN if dispatched else FAILED

        self._finish(operation, status, reason, world)

    def _record(self, operation, result, reason, world):
        now_ns = self._clock_ns()

        event = {
            SESSION_ID_FIELD: self._session_id,
            OPERATION_ID_FIELD: operation.operation_id,
            CLIENT_ID_FIELD: operation.client_id,
            TARGET_FIELD: operation.target,
            ACTION_FIELD: operation.action,
            VALUES_FIELD: dict(operation.values)
            if operation.values is not None else None,
            RESULT_FIELD: result,
            REASON_FIELD: reason,
            SIM_TIME_FIELD: world.get(SIM_TIME_FIELD),
            RECEIVED_MS_FIELD: (operation.received_ns - self._started_ns) // NS_PER_MS,
            LATENCY_MS_FIELD: (now_ns - operation.received_ns) // NS_PER_MS,
        }
        self._events.append(event)
        record_event(EVENTS_TOPIC, event)

    def drain_events(self):
        with self._lock:
            events = list(self._events)
            self._events.clear()
            return events

    def snapshot(self):
        return self._state.snapshot(self._world.snapshot())


    def close(self):
        with self._lock:
            self._closed = True
            operation = self._active
            dispatched = self._dispatched

        if operation is not None:
            self._abort(
                operation,
                self._adapters[operation.target],
                dispatched,
                CONTROLLER_CLOSED,
                self._world.snapshot(),
            )

        for target, adapter in self._adapters.items():
            try:
                adapter.close()
            except Exception:
                self._logger.exception(ADAPTER_CLOSE_ERROR, target)
