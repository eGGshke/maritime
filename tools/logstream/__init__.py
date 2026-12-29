"""Константы сетевого журнала Maritime."""

LOG_FILES = (
    ("server.log", b"[server] "),
    ("bridge.log", b"[bridge] "),
    ("gui.log", b"[gui] "),
)
HOST_DEFAULT = "0.0.0.0"
PORT_DEFAULT = 5760
DIRECTORY_DEFAULT = "run"
ARG_HOST = "--host"
ARG_PORT = "--port"
ARG_DIRECTORY = "--directory"
CLI_DESCRIPTION = "TCP-трансляция журналов Gazebo и Python-моста."
INVALID_PORT = "Порт должен быть в диапазоне 1–65535."
START_MESSAGE = "Журналы Maritime: TCP %s:%d"
LOG_FORMAT = "%(levelname)s: %(message)s"
MAIN_MODULE = "__main__"
READ_MODE = "rb"
NEWLINE = b"\n"
HISTORY_BYTES = 64 * 1024
CHUNK_BYTES = 16 * 1024
POLL_SECONDS = 0.2
SEND_TIMEOUT_SECONDS = 2.0
MAX_CLIENTS = 32
