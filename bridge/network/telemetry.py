"""Второй WebSocket получает существующие каналы, не предоставляя управление."""

import os

import foxglove

from bridge import JSON_ENCODING
from . import (
    DISABLED_PORT, INVALID_TELEMETRY_PORT, TELEMETRY_HOST, TELEMETRY_HOST_ENV,
    TELEMETRY_PORT_ENV, TELEMETRY_SERVER_NAME,
)


def start_telemetry_server(environ=None):
    environ = os.environ if environ is None else environ
    port = int(environ.get(TELEMETRY_PORT_ENV, DISABLED_PORT))
    if port == DISABLED_PORT:
        return None
    if not 1 <= port <= 65535:
        raise ValueError(INVALID_TELEMETRY_PORT)
    # Общий контекст SDK передаёт те же сообщения без повторных подписок Gazebo.
    return foxglove.start_server(
        name=TELEMETRY_SERVER_NAME,
        host=environ.get(TELEMETRY_HOST_ENV, TELEMETRY_HOST),
        port=port,
        capabilities=[],
        supported_encodings=[JSON_ENCODING],
        services=[],
    )
