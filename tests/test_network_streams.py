"""Проверки сетевых журналов и независимого доступа к телеметрии."""

from contextlib import ExitStack
import errno
import json
from pathlib import Path
import socket
from tempfile import TemporaryDirectory
from threading import Event, Thread
import unittest
from unittest.mock import patch

import foxglove
from websockets.sync.client import connect

from bridge.network.telemetry import start_telemetry_server
from bridge.simulation.control_service import create_control_service, handle_control_request
from tests.foxglove_bridge import FoxgloveTestClient, PROTOCOL
from tools.logstream import HISTORY_BYTES
from tools.logstream.server import LogCursor, LogServer

LOCAL = "127.0.0.1"
TCP_TIMEOUT = 3
SERVER_FILE = "server.log"
BRIDGE_FILE = "bridge.log"
GUI_FILE = "gui.log"
SERVER_PREFIX = b"[server] "
BRIDGE_PREFIX = b"[bridge] "
GUI_PREFIX = b"[gui] "
FIRST_LINE = b"first\n"
SECOND_PART = b"sec"
SECOND_REST = b"ond\n"
SECOND_LINE = b"second\n"
REPLACEMENT_LINE = b"new\n"
OLD_LINE = b"obsolete\n"
LARGE_HISTORY = OLD_LINE * (HISTORY_BYTES // len(OLD_LINE) + 2)
TELEMETRY_TOPIC = "/test/network/telemetry"
TELEMETRY_DATA = {"value": 42}
TELEMETRY_SCHEMA = {"title": "NetworkTest", "type": "object", "properties": {"value": {"type": "number"}}}
TELEMETRY_CONFIG = {"MARITIME_TELEMETRY_HOST": LOCAL, "MARITIME_TELEMETRY_PORT": "17601"}
CONTROL_SERVICE = "/sim/control"
CONTROL_REQUEST = {"action": "ping"}
CONTROL_RESPONSE = {"result": "pong"}
NETWORK_RESTRICTED = "Локальные TCP-сокеты запрещены окружением"
SERVER_INFO = "serverInfo"
OP = "op"
CAPABILITIES = "capabilities"
SERVICE_CAPABILITY = "services"
PUBLISH_CAPABILITY = "clientPublish"


class NetworkStreamTest(unittest.TestCase):
    def append(self, path, data):
        with path.open("ab") as stream:
            stream.write(data)

    def free_port(self):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            try:
                probe.bind((LOCAL, 0))
            except OSError as error:
                if error.errno in (errno.EACCES, errno.EPERM):
                    self.skipTest(NETWORK_RESTRICTED)
                raise
            return probe.getsockname()[1]

    def receive_until(self, client, expected):
        data = b""
        while any(fragment not in data for fragment in expected):
            chunk = client.recv(65536)
            self.assertTrue(chunk)
            data += chunk
        return data

    def test_log_cursor_partial_lines_and_truncation(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / SERVER_FILE
            cursor = LogCursor(path, SERVER_PREFIX)
            self.assertEqual(cursor.read(), b"")
            path.write_bytes(FIRST_LINE + SECOND_PART)
            self.assertEqual(cursor.read(), SERVER_PREFIX + FIRST_LINE)
            self.assertEqual(cursor.read(), b"")
            self.append(path, SECOND_REST)
            self.assertEqual(cursor.read(), SERVER_PREFIX + SECOND_LINE)
            path.write_bytes(REPLACEMENT_LINE)
            self.assertEqual(cursor.read(), SERVER_PREFIX + REPLACEMENT_LINE)

    def test_log_cursor_limits_history(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / SERVER_FILE
            path.write_bytes(LARGE_HISTORY + SECOND_LINE)
            cursor = LogCursor(path, SERVER_PREFIX)
            data = b""
            while chunk := cursor.read():
                data += chunk
            self.assertTrue(data.endswith(SERVER_PREFIX + SECOND_LINE))
            self.assertLess(data.count(OLD_LINE), LARGE_HISTORY.count(OLD_LINE))

    def test_log_server_multiple_clients_receive_history_and_updates(self):
        self.free_port()
        with TemporaryDirectory() as directory, LogServer((LOCAL, 0), directory) as server:
            path = Path(directory)
            (path / SERVER_FILE).write_bytes(FIRST_LINE)
            (path / BRIDGE_FILE).write_bytes(SECOND_LINE)
            worker = Thread(target=server.serve_forever, daemon=True)
            worker.start()
            try:
                with (
                    socket.create_connection(server.server_address, timeout=TCP_TIMEOUT) as first,
                    socket.create_connection(server.server_address, timeout=TCP_TIMEOUT) as second,
                ):
                    for client in (first, second):
                        self.receive_until(client, (SERVER_PREFIX + FIRST_LINE, BRIDGE_PREFIX + SECOND_LINE))
                    (path / GUI_FILE).write_bytes(REPLACEMENT_LINE)
                    for client in (first, second):
                        self.receive_until(client, (GUI_PREFIX + REPLACEMENT_LINE,))
            finally:
                server.shutdown()
                worker.join(TCP_TIMEOUT)
            self.assertFalse(worker.is_alive())

    def test_read_only_telemetry_config(self):
        with patch("bridge.network.telemetry.foxglove.start_server") as start:
            self.assertIsNone(start_telemetry_server({}))
            start.assert_not_called()
            self.assertIs(start_telemetry_server(TELEMETRY_CONFIG), start.return_value)
            kwargs = start.call_args.kwargs
            self.assertEqual(kwargs["host"], LOCAL)
            self.assertEqual(kwargs["port"], 17601)
            self.assertEqual(kwargs["capabilities"], [])
            self.assertEqual(kwargs["services"], [])

    def test_two_websocket_servers_share_data_without_remote_services(self):
        port = self.free_port()
        config = dict(TELEMETRY_CONFIG, MARITIME_TELEMETRY_PORT=str(port))
        with ExitStack() as stack:
            control = foxglove.start_server(
                host=LOCAL, port=0,
                capabilities=[foxglove.Capability.Services],
                services=[create_control_service(handle_control_request)],
            )
            stack.callback(control.stop)
            observer = start_telemetry_server(config)
            stack.callback(observer.stop)
            channel = foxglove.Channel(TELEMETRY_TOPIC, schema=TELEMETRY_SCHEMA)
            clients = []
            for server in (control, observer):
                ws = stack.enter_context(connect(
                    f"ws://{LOCAL}:{server.port}", proxy=None, subprotocols=[PROTOCOL],
                    open_timeout=TCP_TIMEOUT, close_timeout=1,
                ))
                info = json.loads(ws.recv(timeout=TCP_TIMEOUT))
                self.assertEqual(info[OP], SERVER_INFO)
                if server is observer:
                    self.assertNotIn(SERVICE_CAPABILITY, info[CAPABILITIES])
                    self.assertNotIn(PUBLISH_CAPABILITY, info[CAPABILITIES])
                client = FoxgloveTestClient(ws)
                client.subscribe(TELEMETRY_TOPIC)
                clients.append(client)

            done = Event()

            def publish():
                while not done.is_set():
                    channel.log(TELEMETRY_DATA)
                    done.wait(0.05)

            worker = Thread(target=publish, daemon=True)
            worker.start()
            try:
                for client in clients:
                    client.wait_until(lambda: TELEMETRY_TOPIC in client.samples, TELEMETRY_TOPIC)
                    self.assertEqual(client.samples[TELEMETRY_TOPIC], TELEMETRY_DATA)
                self.assertEqual(clients[1].services, {})
                call_id = clients[0].send_call(CONTROL_SERVICE, CONTROL_REQUEST)
                self.assertEqual(clients[0].wait_reply(call_id), CONTROL_RESPONSE)
            finally:
                done.set()
                worker.join(TCP_TIMEOUT)
