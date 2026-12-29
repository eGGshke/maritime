"""Независимые TCP-клиенты читают ограниченные порции текущих журналов."""

import os
from pathlib import Path
import select
import socketserver
from threading import BoundedSemaphore

from . import (
    CHUNK_BYTES, HISTORY_BYTES, LOG_FILES, MAX_CLIENTS, NEWLINE, POLL_SECONDS,
    READ_MODE, SEND_TIMEOUT_SECONDS,
)


class LogCursor:
    def __init__(self, path, prefix):
        self._path = path
        self._prefix = prefix
        self._identity = None
        self._offset = 0
        self._pending = b""

    def read(self):
        try:
            with self._path.open(READ_MODE) as stream:
                info = os.fstat(stream.fileno())
                identity = (info.st_dev, info.st_ino)
                if self._identity is None:
                    # Новый клиент получает ограниченный хвост, а не весь большой файл.
                    self._offset = max(0, info.st_size - HISTORY_BYTES)
                    if self._offset:
                        stream.seek(self._offset - 1)
                        if stream.read(1) != NEWLINE:
                            stream.readline(HISTORY_BYTES)
                        self._offset = stream.tell()
                elif identity != self._identity or info.st_size < self._offset:
                    self._offset = 0
                    self._pending = b""
                self._identity = identity
                stream.seek(self._offset)
                chunk = stream.read(CHUNK_BYTES)
                self._offset = stream.tell()
        except FileNotFoundError:
            return b""

        # Не смешиваем половины строки при записи частями; длинные строки ограничиваем.
        records = (self._pending + chunk).split(NEWLINE)
        self._pending = records.pop()
        if len(self._pending) >= CHUNK_BYTES:
            records.append(self._pending)
            self._pending = b""
        return b"".join(self._prefix + record + NEWLINE for record in records)


class LogHandler(socketserver.BaseRequestHandler):
    def handle(self):
        cursors = [LogCursor(self.server.directory / name, prefix) for name, prefix in LOG_FILES]
        self.request.settimeout(SEND_TIMEOUT_SECONDS)
        try:
            while True:
                sent = False
                for cursor in cursors:
                    data = cursor.read()
                    if data:
                        self.request.sendall(data)
                        sent = True
                # Любые данные от клиента не обрабатываются: сервер только на чтение.
                readable, _, _ = select.select([self.request], [], [], 0 if sent else POLL_SECONDS)
                if readable:
                    return
        except (OSError, ValueError):
            # Медленный или отключившийся клиент не влияет на другие соединения.
            return


class LogServer(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(self, address, directory):
        self.directory = Path(directory)
        self._slots = BoundedSemaphore(MAX_CLIENTS)
        super().__init__(address, LogHandler)

    def process_request(self, request, client_address):
        if not self._slots.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except BaseException:
            self._slots.release()
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self._slots.release()
