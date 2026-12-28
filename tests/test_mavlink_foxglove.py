"""Проверки раскладки и пассивного UDP-моста без реального автопилота."""

import json
import math
from pathlib import Path
import unittest
from unittest.mock import Mock

from tools.mavlink import DERIVED_FIELDS, PACKET_TYPE, SOURCE_COMPONENT, SOURCE_SYSTEM
from tools.mavlink.bridge import TelemetryPublisher, encode_message, receive_udp

ROOT = Path(__file__).resolve().parents[1]
LAYOUT_FILE = ROOT / "foxglove" / "MAVLink.json"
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
        configs = layout["configById"]
        visited = set()
        raw_types = set()

        def visit(node):
            if isinstance(node, dict):
                visit(node["first"])
                visit(node["second"])
                return
            self.assertNotIn(node, visited)
            visited.add(node)
            config = configs[node]
            if node.startswith("Tab!"):
                for tab in config["tabs"]:
                    visit(tab["layout"])
            elif node.startswith("RawMessages!"):
                topic = config["topicPath"]
                self.assertTrue(topic.startswith(TOPIC_PREFIX))
                kind = topic.removeprefix(TOPIC_PREFIX)
                self.assertIn(kind, fields)
                raw_types.add(kind)
            elif node.startswith("Plot!"):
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
