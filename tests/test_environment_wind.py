import unittest
from io import StringIO
from unittest.mock import Mock

from gz.msgs10.wind_pb2 import Wind

from bridge.config.environment import load_wind_baseline
from bridge.environment.adapter import EnvironmentOperation
from bridge.environment.controller import EnvironmentController
from bridge.environment.state import EnvironmentState
from bridge.environment.wind import WindAdapter


WIND = 'wind'
SET, RESET = 'set', 'reset'
EAST, NORTH = 'east_mps', 'north_mps'
TOPIC = '/world/sydney_regatta/wind'
ACCEPTED, UNVERIFIED, FAILED = 'accepted', 'unverified', 'failed'
NO_SUBSCRIBERS = 'wind_no_subscribers'
PUBLISH_FAILED = 'wind_publish_failed'
READBACK_UNAVAILABLE = 'wind_readback_unavailable'
SESSION_ID, OPERATION_ID, OTHER_ID = 'wind-session', 'wind-operation', 'other-operation'
CLIENT_ID = 7
CLOCK_NS = 10_000_000_000
DEADLINE_NS = 13_000_000_000
READY_WORLD = {'fresh': True, 'paused': False, 'sim_s': 12.0}
FACTORS, REQUESTED, OBSERVED, STATUS = 'factors', 'requested', 'observed', 'status'
VALUES = {EAST: 3.0, NORTH: -4.0}
BASELINE = {EAST: -1.5, NORTH: 2.5}
SDF_BASELINE = '<sdf><world><wind><linear_velocity>-1.5 2.5 0</linear_velocity></wind></world></sdf>'
SDF_MISSING = '<sdf><world/></sdf>'
SDF_VECTOR = '<sdf><world><wind><linear_velocity>{}</linear_velocity></wind></world></sdf>'
INVALID_VECTORS = ('1 2', '1 2 0 4', 'nan 2 0', '1 inf 0', '1 2 0.1')


class WindAdapterTest(unittest.TestCase):
    def setUp(self):
        self.node = Mock()
        self.publisher = self.node.advertise.return_value
        self.publisher.valid.return_value = True
        self.publisher.has_connections.return_value = True
        self.publisher.publish.return_value = True
        self.adapter = WindAdapter(self.node)
        self.addCleanup(self.adapter.close)

    def operation(self):
        return EnvironmentOperation(CLIENT_ID, WIND, SET, VALUES, CLOCK_NS, DEADLINE_NS, OPERATION_ID)

    def test_publishes_vector_without_claiming_confirmation(self):
        self.node.advertise.assert_called_once_with(TOPIC, Wind)
        self.adapter.start(self.operation())
        self.publisher.publish.assert_called_once()
        message = self.publisher.publish.call_args.args[0]
        self.assertTrue(message.enable_wind)
        self.assertEqual((message.linear_velocity.x, message.linear_velocity.y, message.linear_velocity.z),
                         (3.0, -4.0, 0.0))

        self.assertIsNone(self.adapter.poll(OTHER_ID))
        result = self.adapter.poll(OPERATION_ID)
        self.assertEqual((result.status, result.reason, result.observations),
                         (UNVERIFIED, READBACK_UNAVAILABLE, ()))
        self.assertIsNone(self.adapter.poll(OPERATION_ID))

    def test_without_subscriber_does_not_publish(self):
        self.publisher.has_connections.return_value = False
        self.adapter.start(self.operation())
        self.publisher.publish.assert_not_called()
        result = self.adapter.poll(OPERATION_ID)
        self.assertEqual((result.status, result.reason), (FAILED, NO_SUBSCRIBERS))

    def test_publish_failure(self):
        self.publisher.publish.return_value = False
        self.adapter.start(self.operation())
        result = self.adapter.poll(OPERATION_ID)
        self.assertEqual((result.status, result.reason), (FAILED, PUBLISH_FAILED))

    def test_cancel_removes_result_without_republishing(self):
        self.adapter.start(self.operation())
        self.adapter.cancel(OTHER_ID)
        self.adapter.cancel(OPERATION_ID)
        self.assertIsNone(self.adapter.poll(OPERATION_ID))
        self.publisher.publish.assert_called_once()

    def test_controller_reset_publishes_sdf_baseline(self):
        world = Mock()
        world.snapshot.return_value = READY_WORLD
        state = EnvironmentState(SESSION_ID, clock_ns=lambda: CLOCK_NS)
        state.set_baseline(WIND, load_wind_baseline(StringIO(SDF_BASELINE)))
        controller = EnvironmentController(SESSION_ID, world, state, {WIND: self.adapter},
                                           clock_ns=lambda: CLOCK_NS)
        self.addCleanup(controller.close)

        reply = controller.command(CLIENT_ID, WIND, RESET, None)
        self.assertEqual(reply.result, ACCEPTED)
        controller.tick()
        controller.tick()

        self.publisher.publish.assert_called_once()
        message = self.publisher.publish.call_args.args[0]
        self.assertEqual((message.linear_velocity.x, message.linear_velocity.y, message.linear_velocity.z),
                         (-1.5, 2.5, 0.0))
        factor = controller.snapshot()[FACTORS][WIND]
        self.assertEqual(factor[REQUESTED], BASELINE)
        self.assertIsNone(factor[OBSERVED])
        self.assertEqual(factor[STATUS], UNVERIFIED)


class WindBaselineTest(unittest.TestCase):
    def test_reads_sdf_vector(self):
        self.assertEqual(load_wind_baseline(StringIO(SDF_BASELINE)), BASELINE)

    def test_rejects_missing_or_invalid_vector(self):
        with self.assertRaises(ValueError):
            load_wind_baseline(StringIO(SDF_MISSING))

        for vector in INVALID_VECTORS:
            with self.subTest(vector=vector):
                with self.assertRaises(ValueError):
                    load_wind_baseline(StringIO(SDF_VECTOR.format(vector)))
