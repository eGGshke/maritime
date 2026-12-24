"""Интеграционная проверка /sim/control через WebSocket без GUI и мира Gazebo."""

import json
import struct
import unittest

from tests.foxglove_bridge import BridgeTestCase


HEADER = struct.Struct("<BIII")
REQUEST, RESPONSE = 2, 3


class FoxgloveServiceCalls:
    def discover_service(self):
        info = service = None
        for event in self.announcements("объявление сервиса /sim/control"):
            if not isinstance(event, dict):
                continue
            if event["op"] == "serverInfo":
                info = event
                self.assertIn("services", info["capabilities"])
                self.assertIn("json", info["supportedEncodings"])
            elif event["op"] == "advertiseServices":
                for item in event["services"]:
                    if item["name"] == "/sim/control":
                        self.assertEqual(item["type"], "SimControl")
                        service = item
            if info is not None and service is not None:
                return service["id"]

    def call(self, service_id, call_id, action):
        encoding = b"json"
        header = HEADER.pack(REQUEST, service_id, call_id, len(encoding))
        self.ws.send(header + encoding + json.dumps({"action": action}).encode())

        for frame in self.frames(timeout=6):
            if not isinstance(frame, bytes) or not frame or frame[0] != RESPONSE:
                continue
            self.assertGreaterEqual(len(frame), HEADER.size)
            _, service, call, size = HEADER.unpack_from(frame)
            self.assertEqual((service, call), (service_id, call_id))
            offset = HEADER.size + size
            self.assertEqual(frame[HEADER.size:offset], encoding)
            return json.loads(frame[offset:])


class FoxgloveServiceTest(FoxgloveServiceCalls, BridgeTestCase):
    def test_sim_control(self):
        service_id = self.discover_service()
        for call_id, (action, expected) in enumerate(
            [("ping", "pong"), ("unsupported_action", "invalid")], 1
        ):
            with self.subTest(action=action):
                self.assertEqual(self.call(service_id, call_id, action), {"result": expected})


if __name__ == "__main__":
    unittest.main()
