from gz.msgs10.wind_pb2 import Wind

from bridge.environment import (
    EAST_FIELD, NORTH_FIELD, FAILED, UNVERIFIED,
    WIND_CONTROL_TOPIC, WIND_VERTICAL_MPS,
    WIND_ADVERTISE_ERROR, WIND_NO_SUBSCRIBERS,
    WIND_PUBLISH_FAILED, WIND_READBACK_UNAVAILABLE,
)
from bridge.environment.adapter import (
    EnvironmentOperation, AdapterResult,
)


class WindAdapter:
    def __init__(self, node):
        self._publisher = node.advertise(WIND_CONTROL_TOPIC, Wind)
        self._result: AdapterResult | None = None

        if not self._publisher.valid():
            raise RuntimeError(WIND_ADVERTISE_ERROR)

    def start(self, operation: EnvironmentOperation) -> None:
        self._result = None

        if not self._publisher.has_connections():
            self._result = AdapterResult(
                operation.operation_id,
                FAILED,
                reason=WIND_NO_SUBSCRIBERS,
            )
            return

        message = Wind()
        message.enable_wind = True
        message.linear_velocity.x = operation.values[EAST_FIELD]
        message.linear_velocity.y = operation.values[NORTH_FIELD]
        message.linear_velocity.z = WIND_VERTICAL_MPS

        if not self._publisher.publish(message):
            self._result = AdapterResult(
                operation.operation_id,
                FAILED,
                reason=WIND_PUBLISH_FAILED,
            )
            return

        self._result = AdapterResult(
            operation.operation_id,
            UNVERIFIED,
            reason=WIND_READBACK_UNAVAILABLE,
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
