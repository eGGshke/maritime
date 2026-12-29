"""Проверки раскладки и TCP/UDP-моста без реального автопилота."""

from contextlib import redirect_stderr
import io
import json
import math
from pathlib import Path
import socket
import sys
from types import ModuleType
import unittest
from unittest.mock import MagicMock, Mock, call, patch

from tools.mavlink import DERIVED_FIELDS, PACKET_TYPE, SOURCE_COMPONENT, SOURCE_SYSTEM
from tools.mavlink import bridge
from tools.mavlink import __main__ as cli
from tools.mavlink.__main__ import parse_args
from tools.mavlink.bridge import TelemetryPublisher, encode_message, receive_tcp, receive_udp

ROOT = Path(__file__).resolve().parents[1]
LAYOUT_FILE = ROOT / "foxglove" / "MAVLink.json"
ROS2_LAYOUTS = (LAYOUT_FILE, ROOT / "lichtblick" / "ROS2.json")
FIELDS_FILE = ROOT / "tests" / "fixtures" / "mavlink_fields.json"
TOPIC_PREFIX = "/mavlink/"
ATTITUDE = "ATTITUDE"
POWER_STATUS = "POWER_STATUS"
SYS_STATUS = "SYS_STATUS"
HOME_POSITION = "HOME_POSITION"
BAD_DATA = "BAD_DATA"
ATTITUDE_INPUT = {"roll": math.pi / 2, "pitch": 0, "yaw": -math.pi}
ATTITUDE_EXPECTED = {"roll_deg": 90, "pitch_deg": 0, "yaw_deg": -180}
POWER_INPUT = {"Vcc": 5100, "Vservo": 0}
SYS_INPUT = {"load": 131, "current_battery": -1, "battery_remaining": -1, "voltage_battery": 65535}
INCOMPLETE_HOME = {"q": [1.0, math.nan, 0.0, 0.0], "x": math.inf}
ADDRESS = "192.0.2.10"
OTHER_ADDRESS = "192.0.2.20"
DATAGRAM = b"telemetry"
BLOCKED_DATAGRAM = b"blocked"
TCP_PORT = 5760
TCP_ARGS = ("--tcp-host", ADDRESS)
TCP_PORT_ARG = ("--tcp-port", "5780")
UDP_PORT_ARG = ("--udp-port", "14554")
SOURCE_ARG = ("--source-ip", ADDRESS)
UDP_HOST_ARG = ("--udp-host", "127.0.0.1")
TCP_FIRST_CHUNK = b"partial"
TCP_SECOND_CHUNK = b"remaining"
TCP_EOF = b""
CONNECT_FAILURE = "Connection refused"
RECEIVE_FAILURE = "Connection reset"
BRIDGE_LOGGER = "tools.mavlink.bridge"
INFO_LEVEL = "INFO"
PYMAVLINK_UNAVAILABLE = "pymavlink не установлен; требуется foxglove/requirements-mavlink.txt"
HEARTBEAT_TOPIC = "/mavlink/HEARTBEAT"
ACK_TOPIC = "/mavlink/COMMAND_ACK"
RESULT_TOPIC = "/mavlink/servo/result"
SERVO_TOPIC = "/mavlink/SERVO_OUTPUT_RAW"
COMMAND_TAB = "Команды"
ROS2_TAB = "ROS 2 · 8765"
ROS2_SERVICE = "/mavros/cmd/command"
ROS2_ARMING_SERVICE = "/mavros/cmd/arming"
ROS2_FEEDBACK = {"/mavros/state", "/mavros/rc/out", "/mavros/statustext/recv"}
ROS2_OUTPUTS = {"CallService!ros2Rudder": (1.0, 1500.0), "CallService!ros2Servo": (9.0, 1200.0)}
ROS2_REQUEST = {"broadcast": False, "command": 183, "confirmation": 0}
ROS2_ARMING = {"CallService!ros2Arm": ("ARM", True), "CallService!ros2Disarm": ("DISARM", False)}
ROS2_TIMEOUT_S = 10
BUTTON_TEXT = "buttonText"
ARMING_VALUE = "value"
SERVICE_NAME = "serviceName"
REQUEST_PAYLOAD = "requestPayload"
EDITING_MODE = "editingMode"
TIMEOUT_SECONDS = "timeoutSeconds"
USER_NODES = "userNodes"
PANEL_CONFIGS = "configById"
BROADCAST = "broadcast"
SERVO_SERVICE = "/mavlink/servo/control"
SERVICE_PANEL = "CallService!"
BUTTONS = [{"position": "A"}, {"position": "B"}]
SYSTEM_ARG = ("--system-id", "42")
SERVO_ARG = ("--servo", "9", "1350", "1650")
PWM_RANGE_ARG = "--servo-pwm-range"
WIDE_RANGE = (PWM_RANGE_ARG, "500", "2500")
WIDE_SERVO = ("--servo", "9", "500", "2500")
NARROW_RANGE = (PWM_RANGE_ARG, "1400", "1600")
MAVLINK_MODULE = "pymavlink"
DIALECTS_MODULE = "pymavlink.dialects"
V20_MODULE = "pymavlink.dialects.v20"
SERVO_MODULE = "tools.mavlink.servo"
FOXGLOVE_MODULE = "foxglove"
CLI_PARSE_ARGS = "parse_args"
TCP_RECEIVE = "receive_tcp"
UDP_RECEIVE = "receive_udp"
SOCKET_FACTORY = "socket"
SERVO_KWARG = "servo"


def message(kind, values, system_id=1):
    result = Mock()
    result.get_type.return_value = kind
    result.to_dict.return_value = {PACKET_TYPE: kind, **values}
    result.get_srcSystem.return_value = system_id
    result.get_srcComponent.return_value = 1
    return result


class MavlinkFoxgloveTest(unittest.TestCase):
    def test_all_logged_topics_and_plot_fields(self):
        layout = json.loads(LAYOUT_FILE.read_text())
        fields = json.loads(FIELDS_FILE.read_text())
        configs = layout[PANEL_CONFIGS]
        visited = set()
        raw_types = set()
        commands = []
        feedback = set()
        ros2_feedback = []

        def visit(node, tab_title=None):
            if isinstance(node, dict):
                visit(node["first"], tab_title)
                visit(node["second"], tab_title)
                return
            self.assertNotIn(node, visited)
            visited.add(node)
            config = configs[node]
            if node.startswith("Tab!"):
                for tab in config["tabs"]:
                    visit(tab["layout"], tab["title"])
            elif node.startswith(SERVICE_PANEL):
                if tab_title == ROS2_TAB:
                    return
                self.assertEqual(tab_title, COMMAND_TAB)
                self.assertEqual(config[SERVICE_NAME], SERVO_SERVICE)
                commands.append(json.loads(config[REQUEST_PAYLOAD]))
            elif node.startswith("RawMessages!"):
                topic = config["topicPath"]
                if tab_title == ROS2_TAB:
                    ros2_feedback.append(topic)
                    return
                if tab_title == COMMAND_TAB:
                    feedback.add(topic)
                    return
                self.assertTrue(topic.startswith(TOPIC_PREFIX))
                kind = topic.removeprefix(TOPIC_PREFIX)
                self.assertIn(kind, fields)
                raw_types.add(kind)
            elif node.startswith("Plot!"):
                self.assertNotEqual(tab_title, ROS2_TAB)
                for path in config["paths"]:
                    topic, field = path["value"].split(".")
                    self.assertTrue(topic.startswith(TOPIC_PREFIX))
                    kind = topic.removeprefix(TOPIC_PREFIX)
                    available = set(fields[kind])
                    available.update(target for _, target, _, _ in DERIVED_FIELDS.get(kind, ()))
                    self.assertIn(field, available)
            else:
                self.fail(node)

        visit(layout["layout"])
        self.assertEqual(visited, set(configs))
        self.assertEqual(raw_types, set(fields))
        self.assertEqual(len(raw_types), 26)
        self.assertEqual(commands, BUTTONS)
        self.assertEqual(feedback, {RESULT_TOPIC, ACK_TOPIC, SERVO_TOPIC})
        self.assertCountEqual(ros2_feedback, ROS2_FEEDBACK)

    def test_ros2_service_buttons(self):
        def service_ids(node):
            if isinstance(node, dict):
                yield from service_ids(node["first"])
                yield from service_ids(node["second"])
            elif node.startswith(SERVICE_PANEL):
                yield node

        for path in ROS2_LAYOUTS:
            with self.subTest(layout=path.name):
                layout = json.loads(path.read_text())
                self.assertFalse(layout[USER_NODES])
                configs = layout[PANEL_CONFIGS]
                tabs = configs[layout["layout"]]["tabs"]
                tab, = [item for item in tabs if item["title"] == ROS2_TAB]
                self.assertCountEqual(service_ids(tab["layout"]), [*ROS2_OUTPUTS, *ROS2_ARMING])
                for panel_id, (output, pwm) in ROS2_OUTPUTS.items():
                    panel = configs[panel_id]
                    self.assertEqual(panel[SERVICE_NAME], ROS2_SERVICE)
                    self.assertIs(panel[EDITING_MODE], True)
                    self.assertEqual(panel[TIMEOUT_SECONDS], ROS2_TIMEOUT_S)
                    request = json.loads(panel[REQUEST_PAYLOAD])
                    self.assertEqual(request, dict(ROS2_REQUEST, param1=output, param2=pwm))
                    self.assertIs(request[BROADCAST], False)
                for panel_id, (label, armed) in ROS2_ARMING.items():
                    panel = configs[panel_id]
                    self.assertEqual(panel[SERVICE_NAME], ROS2_ARMING_SERVICE)
                    self.assertEqual(panel[BUTTON_TEXT], label)
                    self.assertIs(panel[EDITING_MODE], False)
                    self.assertEqual(panel[TIMEOUT_SECONDS], ROS2_TIMEOUT_S)
                    request = json.loads(panel[REQUEST_PAYLOAD])
                    self.assertEqual(request, {ARMING_VALUE: armed})
                    self.assertIs(request[ARMING_VALUE], armed)

    def test_servo_options_require_explicit_route_and_two_valid_presets(self):
        self.assertIsNone(parse_args([]).servo)
        for route in (TCP_ARGS, SOURCE_ARG):
            self.assertEqual(parse_args([*route, *SYSTEM_ARG, *SERVO_ARG]).servo, [9, 1350, 1650])
        for argv in (
            [*TCP_ARGS, *SERVO_ARG], [*SYSTEM_ARG, *SERVO_ARG],
            [*TCP_ARGS, "--system-id", "250", *SERVO_ARG],
            [*TCP_ARGS, *SYSTEM_ARG, "--servo", "0", "1350", "1650"],
            [*TCP_ARGS, *SYSTEM_ARG, "--servo", "9", "999", "1650"],
            [*TCP_ARGS, *SYSTEM_ARG, "--servo", "9", "1350", "2001"],
            [*TCP_ARGS, *SYSTEM_ARG, "--servo", "9", "1350", "1350"],
        ):
            with self.subTest(argv=argv), redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                parse_args(argv)

    def test_servo_pwm_range_is_configurable_and_inclusive(self):
        self.assertEqual(parse_args([]).servo_pwm_range, (1000, 2000))
        for route in (TCP_ARGS, SOURCE_ARG):
            args = parse_args([*route, *SYSTEM_ARG, *WIDE_RANGE, *WIDE_SERVO])
            self.assertEqual(args.servo_pwm_range, [500, 2500])
            self.assertEqual(args.servo, [9, 500, 2500])
        for argv in (
            [*TCP_ARGS, *SYSTEM_ARG, *WIDE_SERVO],
            [*TCP_ARGS, *SYSTEM_ARG, *NARROW_RANGE, *SERVO_ARG],
            [PWM_RANGE_ARG, "0", "2000"], [PWM_RANGE_ARG, "2000", "1000"],
            [PWM_RANGE_ARG, "1000", "1000"], [PWM_RANGE_ARG, "1000", "65536"],
        ):
            with self.subTest(argv=argv), redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                parse_args(argv)

    def test_cli_wires_service_and_transport_to_same_servo(self):
        # Подменяем внешние модули: проверка точки входа не требует установленного pymavlink.
        for route, receiver in ((TCP_ARGS, TCP_RECEIVE), (SOURCE_ARG, UDP_RECEIVE)):
            args = parse_args([*route, *SYSTEM_ARG, *SERVO_ARG])
            v20 = ModuleType(V20_MODULE)
            v20.ardupilotmega = Mock()
            servo = ModuleType(SERVO_MODULE)
            servo.ServoControl = Mock()
            servo.create_servo_service = Mock()
            foxglove = Mock()
            modules = {MAVLINK_MODULE: ModuleType(MAVLINK_MODULE), DIALECTS_MODULE: ModuleType(DIALECTS_MODULE),
                       V20_MODULE: v20, SERVO_MODULE: servo, FOXGLOVE_MODULE: foxglove}
            with (
                self.subTest(route=route), patch.dict(sys.modules, modules),
                patch.object(cli, CLI_PARSE_ARGS, return_value=args), patch.object(cli.socket, SOCKET_FACTORY),
                patch.object(cli, receiver) as receive,
            ):
                cli.main()
                control = servo.ServoControl.return_value
                servo.create_servo_service.assert_called_once_with(control)
                self.assertIs(receive.call_args.kwargs[SERVO_KWARG], control)
                control.disconnect.assert_called_once()

    def test_units_source_and_schema(self):
        topic, schema, payload = encode_message(message(ATTITUDE, ATTITUDE_INPUT))
        self.assertEqual(topic, TOPIC_PREFIX + ATTITUDE)
        self.assertEqual(payload[SOURCE_SYSTEM], 1)
        self.assertEqual(payload[SOURCE_COMPONENT], 1)
        self.assertNotIn(PACKET_TYPE, payload)
        for field, expected in ATTITUDE_EXPECTED.items():
            self.assertAlmostEqual(payload[field], expected)
            self.assertEqual(schema["properties"][field]["type"], "number")
        _, _, payload = encode_message(message(POWER_STATUS, POWER_INPUT))
        self.assertAlmostEqual(payload["vcc_v"], 5.1)

    def test_missing_values_are_not_fabricated(self):
        _, schema, payload = encode_message(message(SYS_STATUS, SYS_INPUT))
        self.assertAlmostEqual(payload["load_pct"], 13.1)
        for field in ("battery_current_a", "battery_remaining_pct", "battery_voltage_v"):
            self.assertNotIn(field, payload)
            self.assertIn(field, schema["properties"])
        _, schema, payload = encode_message(message(HOME_POSITION, INCOMPLETE_HOME))
        self.assertIn("q", schema["properties"])
        self.assertNotIn("q", payload)
        self.assertNotIn("x", payload)
        json.dumps(payload, allow_nan=False)

    def test_channel_reuse_and_system_filter(self):
        factory = Mock()
        publisher = TelemetryPublisher(factory, system_id=1)
        publisher.publish(message(ATTITUDE, ATTITUDE_INPUT, system_id=2))
        publisher.publish(message(BAD_DATA, {}))
        factory.assert_not_called()
        publisher.publish(message(ATTITUDE, ATTITUDE_INPUT))
        publisher.publish(message(ATTITUDE, ATTITUDE_INPUT))
        factory.assert_called_once()
        self.assertEqual(factory.return_value.log.call_count, 2)

    def test_udp_only_receives_and_filters_source(self):
        udp = Mock()
        udp.recvfrom.side_effect = [
            (BLOCKED_DATAGRAM, (OTHER_ADDRESS, 14553)),
            (DATAGRAM, (ADDRESS, 14553)),
            (DATAGRAM, (ADDRESS, 14553)),
            (DATAGRAM, (ADDRESS, 14554)),
            KeyboardInterrupt,
        ]
        first, second = Mock(), Mock()
        packet = message(ATTITUDE, ATTITUDE_INPUT)
        first.parse_buffer.return_value = [packet]
        second.parse_buffer.return_value = [packet]
        parser_factory = Mock(side_effect=[first, second])
        publisher = Mock()
        with self.assertRaises(KeyboardInterrupt):
            receive_udp(udp, parser_factory, publisher, source_ip=ADDRESS)
        self.assertEqual(parser_factory.call_count, 2)
        self.assertEqual(first.parse_buffer.call_count, 2)
        self.assertEqual(second.parse_buffer.call_count, 1)
        self.assertEqual(publisher.publish.call_count, 3)
        udp.sendto.assert_not_called()
        udp.send.assert_not_called()

    def test_transport_cli_defaults_and_selection(self):
        args = parse_args([])
        self.assertEqual((args.udp_host, args.udp_port), ("0.0.0.0", 14553))
        self.assertIsNone(args.tcp_host)
        args = parse_args([*UDP_PORT_ARG, *SOURCE_ARG, *UDP_HOST_ARG])
        self.assertEqual((args.udp_host, args.udp_port, str(args.source_ip)), ("127.0.0.1", 14554, ADDRESS))
        args = parse_args(list(TCP_ARGS))
        self.assertEqual((args.tcp_host, args.tcp_port), (ADDRESS, TCP_PORT))
        self.assertIsNone(args.udp_port)
        args = parse_args([*TCP_ARGS, *TCP_PORT_ARG])
        self.assertEqual(args.tcp_port, 5780)

    def test_transport_cli_rejects_ambiguous_arguments(self):
        for argv in (
            [*TCP_ARGS, *UDP_PORT_ARG],
            [*TCP_ARGS, *UDP_HOST_ARG],
            [*TCP_ARGS, *SOURCE_ARG],
            list(TCP_PORT_ARG),
            [*TCP_ARGS, "--tcp-port", "0"],
        ):
            with self.subTest(argv=argv), redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as error:
                parse_args(argv)
            self.assertEqual(error.exception.code, 2)

    def test_tcp_reconnects_after_failure_eof_and_reset(self):
        first, second = MagicMock(), MagicMock()
        first.recv.side_effect = [TCP_FIRST_CHUNK, socket.timeout, TCP_SECOND_CHUNK, TCP_EOF]
        second.recv.side_effect = [DATAGRAM, ConnectionResetError(RECEIVE_FAILURE)]
        first_parser, second_parser = Mock(), Mock()
        packet = message(ATTITUDE, ATTITUDE_INPUT)
        first_parser.parse_buffer.side_effect = [None, [packet]]
        second_parser.parse_buffer.return_value = [packet]
        parser_factory = Mock(side_effect=[first_parser, second_parser])
        publisher = Mock()
        with (
            patch.object(bridge.socket, "create_connection",
                         side_effect=[ConnectionRefusedError(CONNECT_FAILURE), first, second, KeyboardInterrupt]) as connect,
            patch.object(bridge.time, "sleep") as sleep,
            self.assertLogs(BRIDGE_LOGGER, INFO_LEVEL),
            self.assertRaises(KeyboardInterrupt),
        ):
            receive_tcp(ADDRESS, TCP_PORT, parser_factory, publisher)

        self.assertEqual(connect.call_args_list, [call((ADDRESS, TCP_PORT), timeout=5.0)] * 4)
        self.assertEqual(sleep.call_args_list, [call(2.0)] * 3)
        self.assertEqual(parser_factory.call_count, 2)
        self.assertTrue(first_parser.robust_parsing)
        self.assertTrue(second_parser.robust_parsing)
        self.assertEqual(first_parser.parse_buffer.call_args_list, [call(TCP_FIRST_CHUNK), call(TCP_SECOND_CHUNK)])
        second_parser.parse_buffer.assert_called_once_with(DATAGRAM)
        self.assertEqual(publisher.publish.call_args_list, [call(packet), call(packet)])
        for connection in (first, second):
            connection.settimeout.assert_called_once_with(0.5)
            connection.__exit__.assert_called_once()
            connection.send.assert_not_called()
            connection.sendall.assert_not_called()

    def test_tcp_decodes_fragmented_and_coalesced_mavlink_frames(self):
        try:
            from pymavlink.dialects.v20 import ardupilotmega
        except ImportError:
            self.skipTest(PYMAVLINK_UNAVAILABLE)

        encoder = ardupilotmega.MAVLink(None, srcSystem=42, srcComponent=7)
        frame = ardupilotmega.MAVLink_heartbeat_message(10, 3, 0, 0, 3, 3).pack(encoder)
        connection = MagicMock()
        connection.recv.side_effect = [frame[:5], frame[5:] + frame, TCP_EOF]
        channel_factory = Mock()
        publisher = TelemetryPublisher(channel_factory, system_id=42)
        with (
            patch.object(bridge.socket, "create_connection", side_effect=[connection, KeyboardInterrupt]),
            patch.object(bridge.time, "sleep"),
            self.assertLogs(BRIDGE_LOGGER, INFO_LEVEL),
            self.assertRaises(KeyboardInterrupt),
        ):
            receive_tcp(ADDRESS, TCP_PORT, lambda: ardupilotmega.MAVLink(None), publisher)
        channel_factory.assert_called_once()
        self.assertEqual(channel_factory.call_args.args[0], HEARTBEAT_TOPIC)
        self.assertEqual(channel_factory.return_value.log.call_count, 2)
        for published in channel_factory.return_value.log.call_args_list:
            payload = published.args[0]
            self.assertEqual(payload[SOURCE_SYSTEM], 42)
            self.assertEqual(payload[SOURCE_COMPONENT], 7)
