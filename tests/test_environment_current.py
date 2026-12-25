import unittest
from io import StringIO
from unittest.mock import Mock

from gz.msgs10.vector3d_pb2 import Vector3d

from bridge.config.environment import load_current_baseline
from bridge.environment.adapter import EnvironmentOperation
from bridge.environment.controller import EnvironmentController
from bridge.environment.current import CurrentAdapter
from bridge.environment.state import EnvironmentState


CURRENT, WIND = 'current', 'wind'
SET, RESET = 'set', 'reset'
EAST, NORTH = 'east_mps', 'north_mps'
TOPIC = '/ocean_current'
ACCEPTED, UNVERIFIED, FAILED = 'accepted', 'unverified', 'failed'
NO_SUBSCRIBERS = 'current_no_subscribers'
PUBLISH_FAILED = 'current_publish_failed'
READBACK_UNAVAILABLE = 'current_readback_unavailable'
SESSION_ID, OPERATION_ID, OTHER_ID = 'current-session', 'current-operation', 'other-operation'
CLIENT_ID = 7
CLOCK_NS = 10_000_000_000
DEADLINE_NS = 13_000_000_000
READY_WORLD = {'fresh': True, 'paused': False, 'sim_s': 12.0}
FACTORS, REQUESTED, OBSERVED, STATUS = 'factors', 'requested', 'observed', 'status'
BASELINE_FIELD = 'baseline'
BASELINE = {EAST: 0.1, NORTH: -0.2}
WIND_BASELINE = {EAST: 3.0, NORTH: 4.0}
CONTROL_VECTORS = ((0.3, 0.0), (-0.3, 0.0), (0.0, 0.3))
VERTICAL = 0.0
SDF_BASELINE = (
    '<sdf><model><plugin name="gz::sim::systems::Hydrodynamics">'
    '<default_current>0.1 -0.2 0</default_current></plugin></model></sdf>'
)
SDF_VECTOR = (
    '<sdf><model><plugin name="gz::sim::systems::Hydrodynamics">'
    '<default_current>{}</default_current></plugin></model></sdf>'
)
SDF_MISSING = '<sdf><model/></sdf>'
INVALID_VECTORS = ('1 2', '1 2 0 4', 'nan 2 0', '1 inf 0', '1 2 0.1')


class CurrentAdapterTest(unittest.TestCase):
    def setUp(self):
        self.node = Mock()
        self.publisher = self.node.advertise.return_value
        self.publisher.valid.return_value = True
        self.publisher.has_connections.return_value = True
        self.publisher.publish.return_value = True
        self.adapter = CurrentAdapter(self.node)
        self.addCleanup(self.adapter.close)

    def operation(self, east=CONTROL_VECTORS[0][0], north=CONTROL_VECTORS[0][1]):
        values = {EAST: east, NORTH: north}
        return EnvironmentOperation(CLIENT_ID, CURRENT, SET, values, CLOCK_NS, DEADLINE_NS, OPERATION_ID)

    def test_control_vectors_without_false_confirmation(self):
        self.node.advertise.assert_called_once_with(TOPIC, Vector3d)
        for east, north in CONTROL_VECTORS:
            with self.subTest(east=east, north=north):
                self.publisher.reset_mock()
                self.adapter.start(self.operation(east, north))
                self.publisher.publish.assert_called_once()
                message = self.publisher.publish.call_args.args[0]
                self.assertEqual((message.x, message.y, message.z), (east, north, VERTICAL))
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

    def test_cancel_does_not_publish_again(self):
        self.adapter.start(self.operation())
        self.adapter.cancel(OPERATION_ID)
        self.assertIsNone(self.adapter.poll(OPERATION_ID))
        self.publisher.publish.assert_called_once()

    def test_reset_restores_sdf_baseline_without_changing_wind(self):
        world = Mock()
        world.snapshot.return_value = READY_WORLD
        state = EnvironmentState(SESSION_ID, clock_ns=lambda: CLOCK_NS)
        state.set_baseline(CURRENT, load_current_baseline(StringIO(SDF_BASELINE)))
        state.set_baseline(WIND, WIND_BASELINE)
        controller = EnvironmentController(SESSION_ID, world, state, {CURRENT: self.adapter},
                                           clock_ns=lambda: CLOCK_NS)
        self.addCleanup(controller.close)

        reply = controller.command(CLIENT_ID, CURRENT, RESET, None)
        self.assertEqual(reply.result, ACCEPTED)
        controller.tick()
        controller.tick()

        self.publisher.publish.assert_called_once()
        message = self.publisher.publish.call_args.args[0]
        self.assertEqual((message.x, message.y, message.z), (BASELINE[EAST], BASELINE[NORTH], VERTICAL))
        factors = controller.snapshot()[FACTORS]
        self.assertEqual(factors[CURRENT][REQUESTED], BASELINE)
        self.assertIsNone(factors[CURRENT][OBSERVED])
        self.assertEqual(factors[CURRENT][STATUS], UNVERIFIED)
        self.assertEqual(factors[WIND][BASELINE_FIELD], WIND_BASELINE)
        self.assertIsNone(factors[WIND][REQUESTED])


class CurrentBaselineTest(unittest.TestCase):
    def test_reads_sdf_baseline(self):
        self.assertEqual(load_current_baseline(StringIO(SDF_BASELINE)), BASELINE)

    def test_rejects_missing_or_invalid_vector(self):
        with self.assertRaises(ValueError):
            load_current_baseline(StringIO(SDF_MISSING))

        for vector in INVALID_VECTORS:
            with self.subTest(vector=vector):
                with self.assertRaises(ValueError):
                    load_current_baseline(StringIO(SDF_VECTOR.format(vector)))
