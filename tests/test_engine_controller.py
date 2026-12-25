import json
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from bridge.engine import controller as controller_module
from bridge.engine.control_service import handle_control_request
from bridge.engine.controller import EngineController


LEFT, RIGHT = 'left', 'right'
START, STOP = 'start', 'stop'
ACCEPTED, REJECTED = 'accepted', 'rejected'
FRESH, PAUSED = 'fresh', 'paused'
RESULT = 'result'
JSON_ENCODING = 'json'
START_PAYLOAD = b'{"engine":"left","action":"start"}'
MONOTONIC_NS = 'monotonic_ns'
CLIENT, OTHER_CLIENT = 42, 43
SECOND_NS = 1_000_000_000


class EngineControllerTest(unittest.TestCase):
    def setUp(self):
        self.transport = Mock()
        self.transport.start.return_value = ACCEPTED
        self.transport.stop.return_value = ACCEPTED
        self.transport.heartbeat.return_value = True
        self.world = Mock()
        self.world.snapshot.return_value = {FRESH: True, PAUSED: False}
        self.controller = EngineController(self.transport, self.world)

    def test_service_calls_real_controller(self):
        request = SimpleNamespace(client_id=CLIENT, encoding=JSON_ENCODING, payload=START_PAYLOAD)
        response = handle_control_request(request, on_command=self.controller.command)
        self.assertEqual(json.loads(response), {RESULT: ACCEPTED})
        self.transport.start.assert_called_once_with(LEFT)

    def test_independent_commands_without_subscription(self):
        self.assertEqual(self.controller.command(CLIENT, LEFT, START), ACCEPTED)
        self.assertEqual(self.controller.command(OTHER_CLIENT, RIGHT, START), ACCEPTED)
        self.assertEqual(self.controller.command(OTHER_CLIENT, LEFT, START), ACCEPTED)
        self.assertEqual(self.transport.start.call_count, 2)

        self.assertEqual(self.controller.command(OTHER_CLIENT, LEFT, STOP), ACCEPTED)

        self.assertFalse(self.controller.requested_state(LEFT)[0])
        self.assertTrue(self.controller.requested_state(RIGHT)[0])
        self.controller.tick(LEFT)
        self.controller.tick(RIGHT)
        self.transport.stop.assert_called_once_with(LEFT)
        self.transport.heartbeat.assert_called_once_with(RIGHT)

    def test_requested_timestamp_updates_on_start_and_stop(self):
        _, before = self.controller.requested_state(LEFT)
        right_before = self.controller.requested_state(RIGHT)
        started = before + SECOND_NS
        stopped = started + 2 * SECOND_NS

        with patch.object(controller_module, MONOTONIC_NS, return_value=started):
            self.assertEqual(self.controller.command(CLIENT, LEFT, START), ACCEPTED)
        self.assertEqual(self.controller.requested_state(LEFT), (True, started))

        with patch.object(controller_module, MONOTONIC_NS, return_value=started + SECOND_NS):
            self.assertEqual(self.controller.command(OTHER_CLIENT, LEFT, START), ACCEPTED)
        self.assertEqual(self.controller.requested_state(LEFT), (True, started))
        self.transport.start.assert_called_once_with(LEFT)

        with patch.object(controller_module, MONOTONIC_NS, return_value=stopped):
            self.assertEqual(self.controller.command(CLIENT, LEFT, STOP), ACCEPTED)
        self.assertEqual(self.controller.requested_state(LEFT), (False, stopped))
        self.assertEqual(self.controller.requested_state(RIGHT), right_before)

    def test_close_releases_resources(self):
        self.controller.close()
        self.assertEqual(self.controller.command(CLIENT, LEFT, START), REJECTED)
        self.transport.start.assert_not_called()
