"""Общий запуск изолированного моста для проверок Foxglove."""

import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import time
import unittest
import uuid

from websockets.sync.client import connect


ROOT = Path(__file__).resolve().parents[1]
PROTOCOL = "foxglove.sdk.v1"


def stop_process(child):
    child.terminate()
    try:
        child.wait(timeout=5)
    except subprocess.TimeoutExpired:
        child.kill()
        child.wait()


class BridgeTestCase(unittest.TestCase):
    def setUp(self):
        self._announcements = []
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]

        self.partition = "foxglove_test_" + uuid.uuid4().hex
        self.bridge_env = dict(os.environ, WAMV_PORT=str(port), GZ_IP="127.0.0.1",
                               GZ_PARTITION=self.partition)
        child = subprocess.Popen([sys.executable, "-B", "bridge.py"], cwd=ROOT,
                                 env=self.bridge_env)
        self.addCleanup(stop_process, child)

        deadline = time.monotonic() + 8
        while time.monotonic() < deadline:
            if child.poll() is not None:
                self.fail(f"bridge.py завершился с кодом {child.returncode}")
            try:
                self.ws = self.enterContext(connect(
                    f"ws://127.0.0.1:{port}", proxy=None,
                    subprotocols=[PROTOCOL], open_timeout=2, close_timeout=1,
                ))
                break
            except ConnectionRefusedError:
                time.sleep(0.05)
        else:
            self.fail(f"bridge.py не открыл порт {port} за 8 с")
        self.assertEqual(self.ws.subprotocol, PROTOCOL)

    def announcements(self, expected, timeout=4):
        yield from self._announcements
        yield from self.frames(expected, timeout=timeout)

    def frames(self, expected="ответ сервиса", timeout=4):
        """Один срок ожидания, даже если приходят посторонние сообщения."""
        deadline = time.monotonic() + timeout
        while (remaining := deadline - time.monotonic()) > 0:
            try:
                frame = self.ws.recv(timeout=remaining)
            except TimeoutError:
                break
            if isinstance(frame, str):
                frame = json.loads(frame)
                if frame["op"] == "serviceCallFailure":
                    self.fail(f"Ошибка вызова сервиса {frame}")
                if frame["op"] in {"serverInfo", "advertise", "advertiseServices"}:
                    self._announcements.append(frame)
            yield frame
        self.fail(f"За {timeout} с не получено ожидаемое сообщение ({expected})")
