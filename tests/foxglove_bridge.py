"""Общий запуск изолированного моста для проверок Foxglove."""

import json
import os
from pathlib import Path
import signal
import socket
import struct
import subprocess
import sys
import time
import unittest
import uuid

from websockets.sync.client import connect


ROOT = Path(__file__).resolve().parents[1]
PROTOCOL = "foxglove.sdk.v1"

OP = "op"
ADVERTISE = "advertise"
ADVERTISE_SERVICES = "advertiseServices"
SERVICE_FAILURE = "serviceCallFailure"
SUBSCRIBE = "subscribe"
UNSUBSCRIBE = "unsubscribe"
CHANNELS = "channels"
SERVICES = "services"
TOPIC = "topic"
NAME = "name"
ID = "id"
CHANNEL_ID = "channelId"
SUBSCRIPTIONS = "subscriptions"
SUBSCRIPTION_IDS = "subscriptionIds"
ENCODING = b"json"
MESSAGE_DATA = 1
SERVICE_REQUEST = 2
SERVICE_RESPONSE = 3
MESSAGE_HEADER = struct.Struct("<BIQ")
SERVICE_HEADER = struct.Struct("<BIII")
FRAME_TIMEOUT = 4
WAIT_ERROR = "За {} с не получено: {}"
CHANNELS_DESCRIPTION = "каналы {}"
SERVICE_DESCRIPTION = "сервис {}"
REPLY_DESCRIPTION = "ответ на запрос {}"
SERVICE_ERROR = "Ошибка вызова сервиса: {}"
RESPONSE_ERROR = "Некорректный заголовок ответа сервиса"
PROCESS_STOP_TIMEOUT = 5
BRIDGE_SCRIPT = "bridge.py"
PYTHON_NO_BYTECODE = "-B"
BRIDGE_START_TIMEOUT = 8


class FoxgloveTestClient:
    """Обрабатывает телеметрию и ответы сервисов в одном потоке WebSocket."""

    def __init__(self, ws):
        self.ws = ws
        self.channels = {}
        self.services = {}
        self.subscriptions = {}
        self.samples = {}
        self.versions = {}
        self.pending = {}
        self.replies = {}
        self._next_subscription = 1
        self._next_call = 1

    def receive(self, timeout):
        frame = self.ws.recv(timeout=timeout)
        if isinstance(frame, str):
            event = json.loads(frame)
            operation = event[OP]
            if operation == ADVERTISE:
                self.channels.update((channel[TOPIC], channel[ID]) for channel in event[CHANNELS])
            elif operation == ADVERTISE_SERVICES:
                self.services.update((service[NAME], service[ID]) for service in event[SERVICES])
            elif operation == SERVICE_FAILURE:
                raise AssertionError(SERVICE_ERROR.format(event))
        elif frame[0] == MESSAGE_DATA:
            _, sub_id, _ = MESSAGE_HEADER.unpack_from(frame)
            topic = self.subscriptions.get(sub_id)
            if topic is not None:
                self.samples[topic] = json.loads(frame[MESSAGE_HEADER.size:])
                self.versions[topic] = self.versions.get(topic, 0) + 1
        elif frame[0] == SERVICE_RESPONSE:
            _, service_id, call_id, length = SERVICE_HEADER.unpack_from(frame)
            offset = SERVICE_HEADER.size + length
            if self.pending.get(call_id) != service_id or frame[SERVICE_HEADER.size:offset] != ENCODING:
                raise AssertionError(RESPONSE_ERROR)
            self.replies[call_id] = json.loads(frame[offset:])
            del self.pending[call_id]

    def wait_until(self, predicate, description, timeout=FRAME_TIMEOUT):
        deadline = time.monotonic() + timeout
        while not predicate():
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise AssertionError(WAIT_ERROR.format(timeout, description))
            try:
                self.receive(remaining)
            except TimeoutError:
                raise AssertionError(WAIT_ERROR.format(timeout, description)) from None

    def subscribe(self, *topics):
        self.wait_until(lambda: all(topic in self.channels for topic in topics), CHANNELS_DESCRIPTION.format(topics))
        subscriptions = []
        for topic in topics:
            if topic in self.subscriptions.values():
                continue
            sub_id = self._next_subscription
            self._next_subscription += 1
            self.subscriptions[sub_id] = topic
            subscriptions.append({ID: sub_id, CHANNEL_ID: self.channels[topic]})
        if subscriptions:
            self.ws.send(json.dumps({OP: SUBSCRIBE, SUBSCRIPTIONS: subscriptions}))

    def unsubscribe(self, *topics):
        sub_ids = [sub_id for sub_id, topic in self.subscriptions.items() if topic in topics]
        if sub_ids:
            self.ws.send(json.dumps({OP: UNSUBSCRIBE, SUBSCRIPTION_IDS: sub_ids}))
        for sub_id in sub_ids:
            topic = self.subscriptions.pop(sub_id)
            self.samples.pop(topic, None)

    def send_call(self, service, payload):
        return self.send_raw_call(service, json.dumps(payload).encode())

    def send_raw_call(self, service, payload):
        self.wait_until(lambda: service in self.services, SERVICE_DESCRIPTION.format(service))
        service_id = self.services[service]
        call_id = self._next_call
        self._next_call += 1
        self.pending[call_id] = service_id
        header = SERVICE_HEADER.pack(SERVICE_REQUEST, service_id, call_id, len(ENCODING))
        self.ws.send(header + ENCODING + payload)
        return call_id

    def wait_reply(self, call_id, timeout=FRAME_TIMEOUT):
        self.wait_until(lambda: call_id in self.replies, REPLY_DESCRIPTION.format(call_id), timeout)
        return self.replies.pop(call_id)


def stop_process(child):
    # Test processes are launched in a separate session, including their workers.
    try:
        os.killpg(child.pid, signal.SIGTERM)
    except ProcessLookupError:
        pass
    try:
        child.wait(timeout=PROCESS_STOP_TIMEOUT)
    except subprocess.TimeoutExpired:
        pass
    finally:
        try:
            os.killpg(child.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        child.wait()


class BridgeTestCase(unittest.TestCase):
    def setUp(self):
        self._announcements = []
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]

        self.partition = "foxglove_test_" + uuid.uuid4().hex
        self.url = f"ws://127.0.0.1:{port}"
        self.bridge_env = dict(os.environ, WAMV_PORT=str(port), GZ_IP="127.0.0.1",
                               GZ_PARTITION=self.partition, WAMV_RECORD_DISABLE="1")
        self.start_bridge()
        self.ws = self.connect_bridge()

    def start_bridge(self):
        child = subprocess.Popen([sys.executable, PYTHON_NO_BYTECODE, BRIDGE_SCRIPT], cwd=ROOT,
                                 env=self.bridge_env, start_new_session=True)
        self.bridge_process = child
        self.addCleanup(stop_process, child)

    def connect_bridge(self):
        child = self.bridge_process
        deadline = time.monotonic() + BRIDGE_START_TIMEOUT
        while time.monotonic() < deadline:
            if child.poll() is not None:
                self.fail(f"bridge.py завершился с кодом {child.returncode}")
            try:
                ws = self.enterContext(connect(
                    self.url, proxy=None,
                    subprotocols=[PROTOCOL], open_timeout=2, close_timeout=1,
                ))
                self.assertEqual(ws.subprotocol, PROTOCOL)
                return ws
            except ConnectionRefusedError:
                time.sleep(0.05)
        else:
            self.fail(f"bridge.py не открыл {self.url} за {BRIDGE_START_TIMEOUT} с")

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
