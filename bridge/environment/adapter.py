from dataclasses import dataclass
from typing import Protocol

from bridge.environment import PRIMARY


@dataclass(frozen=True, slots=True)
class EnvironmentOperation:
    client_id: int
    target: str
    action: str
    values: dict | None
    received_ns: int
    deadline_ns: int
    operation_id: str | None = None


@dataclass(frozen=True, slots=True)
class AdapterObservation:
    values: dict | None
    source: str | None
    channel: str = PRIMARY
    reason: str | None = None


@dataclass(frozen=True, slots=True)
class AdapterResult:
    operation_id: str
    status: str
    observations: tuple[AdapterObservation, ...] = ()
    reason: str | None = None


class EnvironmentAdapter(Protocol):
    def start(self, operation: EnvironmentOperation) -> None:
        ...

    def poll(self, operation_id: str) -> AdapterResult | None:
        ...

    def cancel(self, operation_id: str) -> None:
        ...

    def close(self) -> None:
        ...
