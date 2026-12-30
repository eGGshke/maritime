"""Локальный протокол: одна ограниченная JSON-строка на запрос и ответ."""
import json
import os
import socket
from pathlib import Path
from socketserver import StreamRequestHandler, ThreadingUnixStreamServer
from threading import Thread

from . import IPC_MAX_BYTES, IPC_TIMEOUT_S, POLL_INTERVAL, READ_BINARY


class IPCError(Exception):
    pass


def read(stream):
    data = stream.readline(IPC_MAX_BYTES + 1)
    if not data.endswith(b"\n") or len(data) > IPC_MAX_BYTES:
        raise IPCError()
    value = json.loads(data)
    if not isinstance(value, dict):
        raise IPCError()
    return value


def encode(value):
    data = json.dumps(value, allow_nan=False).encode() + b"\n"
    if len(data) > IPC_MAX_BYTES:
        raise IPCError()
    return data


def request(path, data, timeout=IPC_TIMEOUT_S):
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as conn:
            conn.settimeout(timeout)
            conn.connect(path)
            conn.sendall(encode(data))
            with conn.makefile(READ_BINARY) as stream:
                return read(stream)
    except (OSError, ValueError, IPCError):
        raise IPCError() from None


class Server:
    def __init__(self, path, handler):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if self.path.is_socket():
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as conn:
                conn.settimeout(IPC_TIMEOUT_S)
                try:
                    conn.connect(path)
                except ConnectionRefusedError:
                    self.path.unlink()
                else:
                    raise IPCError()
        class Handler(StreamRequestHandler):
            def handle(self):
                self.connection.settimeout(IPC_TIMEOUT_S)
                try:
                    response = handler(read(self.rfile))
                    self.wfile.write(encode(response))
                except (OSError, ValueError, IPCError, TypeError, KeyError):
                    pass

        self.server = ThreadingUnixStreamServer(path, Handler)
        self.server.daemon_threads = True
        os.chmod(path, 0o600)
        self.thread = Thread(target=self.server.serve_forever, kwargs={POLL_INTERVAL: IPC_TIMEOUT_S}, daemon=True)
        self.thread.start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()
        self.path.unlink(missing_ok=True)
