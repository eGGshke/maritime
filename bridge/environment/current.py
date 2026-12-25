from gz.msgs10.vector3d_pb2 import Vector3d

from bridge.environment import (
    EAST_FIELD, NORTH_FIELD, FAILED, UNVERIFIED,
    CURRENT_CONTROL_TOPIC, CURRENT_VERTICAL_MPS,
    CURRENT_ADVERTISE_ERROR, CURRENT_NO_SUBSCRIBERS,
    CURRENT_PUBLISH_FAILED, CURRENT_READBACK_UNAVAILABLE,
)
from bridge.environment.adapter import EnvironmentOperation, AdapterResult


class CurrentAdapter:
    def __init__(self, node):
        self._publisher = node.advertise(CURRENT_CONTROL_TOPIC, Vector3d)
        self._result: AdapterResult | None = None

        if not self._publisher.valid():
            raise RuntimeError(CURRENT_ADVERTISE_ERROR)

    def start(self, operation: EnvironmentOperation) -> None:
        self._result = None

        if not self._publisher.has_connections():
            self._result = AdapterResult(
                operation.operation_id,
                FAILED,
                reason=CURRENT_NO_SUBSCRIBERS,
            )
            return

        message = Vector3d(
            x=operation.values[EAST_FIELD],
            y=operation.values[NORTH_FIELD],
            z=CURRENT_VERTICAL_MPS,
        )

        if not self._publisher.publish(message):
            self._result = AdapterResult(
                operation.operation_id,
                FAILED,
                reason=CURRENT_PUBLISH_FAILED,
            )
            return

        self._result = AdapterResult(
            operation.operation_id,
            UNVERIFIED,
            reason=CURRENT_READBACK_UNAVAILABLE,
        )

    def poll(self, operation_id: str) -> AdapterResult | None:
        result = self._result

        if result is None or result.operation_id != operation_id:
            return None

        self._result = None
        return result

    def cancel(self, operation_id: str) -> None:
        if self._result is not None:
            if self._result.operation_id == operation_id:
                self._result = None

    def close(self) -> None:
        self._result = None
        self._publisher = None
