import json
import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from bridge.engine.control_service import (
    create_engine_control_service,
    handle_control_request,
)


class EngineControlTest(unittest.TestCase):
    def call(self, payload, handler, encoding="json"):
        request = SimpleNamespace(
            encoding=encoding,
            payload=payload,
        )

        return json.loads(
            handle_control_request(
                request,
                on_command=handler,
            )
        )

    def test_valid_commands(self):
        for engine in ("left", "right"):
            for action in ("start", "stop"):
                with self.subTest(engine=engine, action=action):
                    handler = Mock(return_value="accepted")
                    payload = json.dumps({
                        "engine": engine,
                        "action": action,
                    }).encode()

                    self.assertEqual(
                        self.call(payload, handler),
                        {"result": "accepted"},
                    )

                    handler.assert_called_once_with(
                        engine, action,
                    )

    def test_invalid_commands(self):
        payloads = (
            b'{"engine":"center","action":"start"}',
            b'{"engine":"left","action":"reverse"}',
            b'{"engine":"all","action":"start"}',
            b'{"engine":"all","action":"stop"}',
            b'{"engine":"left"}',
            b'{"action":"stop"}',
            b'{"engine":1,"action":"start"}',
            b'{"engine":"left","action":true}',
            b'{"engine":"left","action":"start","extra":1}',
            b'{"engine":"left","engine":"right","action":"start"}',
            b'{"engine":',
            b'[]',
            b'null',
        )

        for payload in payloads:
            with self.subTest(payload=payload):
                handler = Mock()

                self.assertEqual(
                    self.call(payload, handler),
                    {"result": "invalid"},
                )

                handler.assert_not_called()

    def test_invalid_encoding(self):
        handler = Mock()

        self.assertEqual(
            self.call(b"", handler, encoding="binary"),
            {"result": "invalid"},
        )

        handler.assert_not_called()

    def test_service_schema(self):
        service = create_engine_control_service()

        self.assertEqual(
            service.name, "/wamv/engine/control",
        )
        self.assertEqual(
            service.schema.name, "EngineControl",
        )

        request = json.loads(service.schema.request.schema.data)
        response = json.loads(service.schema.response.schema.data)

        self.assertEqual(
            request["required"], ["engine", "action"],
        )
        self.assertFalse(request["additionalProperties"])
        self.assertEqual(
            request["properties"]["engine"]["enum"],
            ["left", "right"],
        )
        self.assertEqual(
            request["properties"]["action"]["enum"],
            ["start", "stop"],
        )
        self.assertEqual(
            response["properties"]["result"]["enum"],
            ["accepted", "invalid", "busy", "stale",
             "rejected", "unknown"],
        )
