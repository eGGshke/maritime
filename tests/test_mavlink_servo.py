"""Кнопки раскладки → Foxglove WebSocket → MAVLink без подключения к оборудованию."""

import json
import unittest
from unittest.mock import MagicMock, Mock, patch

from tests.test_mavlink_foxglove import (
    ADDRESS, BUTTONS, LAYOUT_FILE, OTHER_ADDRESS, PANEL_CONFIGS, PYMAVLINK_UNAVAILABLE, REQUEST_PAYLOAD,
    RESULT_TOPIC, SERVICE_NAME, SERVO_SERVICE,
)
from tools.mavlink import bridge

try:
    from pymavlink.dialects.v20 import ardupilotmega as mav
except ImportError:
    mav = None

if mav is not None:
    import foxglove
    from websockets.sync.client import connect
    from tests.foxglove_bridge import FoxgloveTestClient, PROTOCOL
    from tools.mavlink.servo import ServoControl, create_servo_service


SYSTEM_ID = 42
PRESETS = (9, 1350, 1650)
SENDER = (ADDRESS, 40123)
OTHER_SENDER = (OTHER_ADDRESS, 40123)
WS_URL = "ws://127.0.0.1:{}"
ENCODING = "json"
BAD_REQUESTS = (b'{', b'[]', b'{"position":"C"}', b'{"position":"A","pwm_us":1250}')
INVALID = {"result": "invalid"}
OFFLINE = {"result": "offline"}
DISABLED = {"result": "disabled"}
SENT_A = {"result": "sent", "channel": 9, "pwm_us": 1350}
SENT_B = {"result": "sent", "channel": 9, "pwm_us": 1650}
COMMAND = "COMMAND_LONG"
CLOCK = "tools.mavlink.servo.monotonic"


def heartbeat(system=SYSTEM_ID, component=1):
    encoder = mav.MAVLink(None, srcSystem=system, srcComponent=component)
    return mav.MAVLink_heartbeat_message(10, 3, 0, 0, 3, 3).pack(encoder)


@unittest.skipIf(mav is None, PYMAVLINK_UNAVAILABLE)
class ServoTest(unittest.TestCase):
    def client(self, control):
        server = foxglove.start_server(
            port=0,
            capabilities=[foxglove.Capability.Services],
            supported_encodings=[ENCODING],
            services=[create_servo_service(control)],
        )
        self.addCleanup(server.stop)
        ws = self.enterContext(connect(WS_URL.format(server.port), subprotocols=[PROTOCOL], proxy=None))
        return FoxgloveTestClient(ws)

    def test_buttons_disabled_by_default_and_reject_raw_pwm(self):
        client = self.client(None)
        for payload in BUTTONS:
            self.assertEqual(client.wait_reply(client.send_call(SERVO_SERVICE, payload)), {**payload, **DISABLED})
        for payload in BAD_REQUESTS:
            self.assertEqual(client.wait_reply(client.send_raw_call(SERVO_SERVICE, payload)), INVALID)

    def test_layout_sends_one_targeted_tcp_frame_per_click(self):
        control = ServoControl(SYSTEM_ID, PRESETS)
        client = self.client(control)
        client.subscribe(RESULT_TOPIC)
        configs = json.loads(LAYOUT_FILE.read_text())[PANEL_CONFIGS]
        requests = [panel[REQUEST_PAYLOAD].encode() for panel in configs.values() if panel.get(SERVICE_NAME) == SERVO_SERVICE]
        connection = MagicMock()
        stream = iter([heartbeat(), None])

        def receive(_):
            frame = next(stream)
            if frame is not None:
                return frame
            connection.sendall.assert_not_called()
            for request, expected in zip(requests, (SENT_A, SENT_B), strict=True):
                reply = client.wait_reply(client.send_raw_call(SERVO_SERVICE, request))
                self.assertEqual(reply, {**json.loads(request), **expected})
                client.wait_until(lambda: client.samples.get(RESULT_TOPIC) == reply, RESULT_TOPIC)
            return bytes()

        connection.recv.side_effect = receive
        with (
            patch.object(bridge.socket, "create_connection", side_effect=[connection, KeyboardInterrupt]),
            patch.object(bridge.time, "sleep"),
            self.assertRaises(KeyboardInterrupt),
        ):
            bridge.receive_tcp(ADDRESS, 5760, lambda: mav.MAVLink(None), Mock(), control)
        self.assertEqual(control.move(BUTTONS[0]["position"]), OFFLINE)
        self.assertEqual(connection.sendall.call_count, 2)
        for index, call in enumerate(connection.sendall.call_args_list):
            message = mav.MAVLink(None).parse_char(call.args[0])
            self.assertEqual((message.get_type(), message.command, message.get_seq()), (COMMAND, 183, index))
            self.assertEqual((message.target_system, message.target_component), (42, 1))
            self.assertEqual((message.param1, message.param2), (9, PRESETS[index + 1]))

    def test_udp_reply_requires_recent_target_heartbeat_from_allowed_source(self):
        control = ServoControl(SYSTEM_ID, PRESETS)
        udp = Mock()
        udp.recvfrom.side_effect = [
            (heartbeat(), OTHER_SENDER), (heartbeat(43), SENDER), (heartbeat(component=2), SENDER), KeyboardInterrupt,
        ]
        with self.assertRaises(KeyboardInterrupt):
            bridge.receive_udp(udp, lambda: mav.MAVLink(None), Mock(), ADDRESS, control)
        self.assertEqual(control.move("A"), OFFLINE)
        udp.recvfrom.side_effect = [(heartbeat(), SENDER), KeyboardInterrupt]
        with patch(CLOCK, side_effect=[5.0, 5.5, 8.0]):
            with self.assertRaises(KeyboardInterrupt):
                bridge.receive_udp(udp, lambda: mav.MAVLink(None), Mock(), ADDRESS, control)
            self.assertEqual(control.move("B"), SENT_B)
            self.assertEqual(control.move("A"), OFFLINE)
        udp.sendto.assert_called_once()
        frame, destination = udp.sendto.call_args.args
        self.assertEqual(destination, SENDER)
        self.assertEqual(mav.MAVLink(None).parse_char(frame).param2, 1650)
