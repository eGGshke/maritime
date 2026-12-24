import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from xml.etree import ElementTree as ET

from gz.msgs10.double_pb2 import Double
from gz.msgs10.model_pb2 import Model

from bridge.engine import state as state_module
from bridge.engine.state import EngineSample, EngineSnapshot, EngineState, classify_state
from bridge.telemetry import engine as telemetry_module
from bridge.telemetry.engine import EngineTelemetry


SECOND_NS = 1_000_000_000
MS_NS = 1_000_000
NOW = 10 * SECOND_NS
LEFT, RIGHT = 'left', 'right'
LEFT_JOINT = 'left_engine_propeller_joint'
RIGHT_JOINT = 'right_engine_propeller_joint'
OTHER_JOINT = 'unrelated_joint'
LEFT_THRUST = '/model/wamv/joint/left_engine_propeller_joint/cmd_thrust'
RIGHT_THRUST = '/model/wamv/joint/right_engine_propeller_joint/cmd_thrust'
JOINT_TOPIC = '/wamv/engine/joint_state'
LEFT_STATE = '/wamv/engine/left/state'
RIGHT_STATE = '/wamv/engine/right/state'

STOPPED, STARTING, RUNNING = 'stopped', 'starting', 'running'
STOPPING, FAULT, UNKNOWN = 'stopping', 'fault', 'unknown'
STATUS, ACTUAL, FRESH = 'status', 'actual_running', 'fresh'
VELOCITY, THRUST, AGE = 'omega_rad_s', 'thrust_n', 'age_ms'
THRUST_AGE, SIM_S = 'thrust_age_ms', 'sim_s'
MONOTONIC_NS, CHANNEL = 'monotonic_ns', 'Channel'
NOT_A_NUMBER, INFINITY = float('nan'), float('inf')
JOINT_STATE_PUBLISHER = 'gz::sim::systems::JointStatePublisher'
MODEL_PATH = Path(__file__).resolve().parents[1] / 'sim/models/wam-v/model.sdf'
MODEL_TAG, PLUGIN_TAG, NAME_ATTR = 'model', 'plugin', 'name'
TOPIC_TAG, JOINT_TAG, RATE_TAG = 'topic', 'joint_name', 'update_rate'
JOINT_STATE_RATE = '20'

STATUS_CASES = (
    (STOPPED, False, 0.0, NOW - 100 * MS_NS, NOW - 2 * SECOND_NS),
    (STARTING, True, 0.0, NOW - 10 * MS_NS, NOW - 100 * MS_NS),
    (RUNNING, True, 60.0, NOW - 100 * MS_NS, NOW - 2 * SECOND_NS),
    (RUNNING, True, -60.0, NOW - 100 * MS_NS, NOW - 2 * SECOND_NS),
    (STOPPING, False, 60.0, NOW - 10 * MS_NS, NOW - 100 * MS_NS),
    (FAULT, True, 0.0, NOW - 100 * MS_NS, NOW - 2 * SECOND_NS),
    (FAULT, False, 60.0, NOW - 100 * MS_NS, NOW - 2 * SECOND_NS),
    (UNKNOWN, True, None, NOW, NOW - 100 * MS_NS),
    (UNKNOWN, True, 60.0, NOW - 500 * MS_NS - 1, NOW - 2 * SECOND_NS),
    (RUNNING, True, 60.0, NOW - 500 * MS_NS, NOW - 2 * SECOND_NS),
    (STOPPED, False, 0.1, NOW - 100 * MS_NS, NOW - 2 * SECOND_NS),
    (STARTING, True, 60.0, NOW - 200 * MS_NS, NOW - 100 * MS_NS),
    (STOPPING, False, 0.0, NOW - 200 * MS_NS, NOW - 100 * MS_NS),
    (STARTING, True, 0.0, NOW - 100 * MS_NS, NOW - SECOND_NS),
    (FAULT, True, 0.0, NOW - 100 * MS_NS, NOW - SECOND_NS - 1),
)


def joint_message(values):
    msg = Model()
    msg.header.stamp.sec = 12
    msg.header.stamp.nsec = 345 * MS_NS

    for name, value in values.items():
        joint = msg.joint.add()
        joint.name = name
        joint.axis1.velocity = value

    return msg


class EngineStateTest(unittest.TestCase):
    def test_six_statuses_and_limits(self):
        for expected, requested, velocity, sample_ns, changed in STATUS_CASES:
            with self.subTest(expected=expected, velocity=velocity, changed=changed):
                sample = None if velocity is None else EngineSample(velocity, sample_ns, 123)
                snapshot = EngineSnapshot(None, sample, NOW)
                self.assertEqual(classify_state(snapshot, requested, changed), expected)

    def test_snapshot_and_nonfinite_data(self):
        left, right = EngineState(), EngineState()

        with patch.object(state_module, MONOTONIC_NS, return_value=NOW):
            left.update_thrust(40.0)
            left.update_velocity(75.0, 3 * SECOND_NS)
            snapshot = left.snapshot()
            self.assertEqual(snapshot.thrust.value, 40.0)
            self.assertEqual(snapshot.velocity.value, 75.0)
            self.assertEqual(snapshot.velocity.sim_ns, 3 * SECOND_NS)
            self.assertEqual(snapshot.captured_ns, NOW)
            self.assertIsNone(right.snapshot().velocity)

            left.update_velocity(NOT_A_NUMBER, 4 * SECOND_NS)
            self.assertIsNone(left.snapshot().velocity)
            left.update_thrust(INFINITY)
            self.assertIsNone(left.snapshot().thrust)
            self.assertEqual(snapshot.velocity.value, 75.0)


class EngineTelemetryTest(unittest.TestCase):
    def setUp(self):
        self.requested = {LEFT: (True, NOW - 2 * SECOND_NS), RIGHT: (False, NOW - 2 * SECOND_NS)}
        self.controller = Mock()
        self.controller.requested_state.side_effect = self.requested.__getitem__
        self.channels = {}

        def make_channel(topic, schema):
            channel = Mock()
            self.channels[topic] = channel
            return channel

        with patch.object(telemetry_module.foxglove, CHANNEL, side_effect=make_channel):
            self.telemetry = EngineTelemetry(self.controller)

        self.node = Mock()
        self.node.subscribe.return_value = True
        self.telemetry.subscribe(self.node)
        self.callbacks = {call.args[1]: call.args[2] for call in self.node.subscribe.call_args_list}

    def update(self, ns, values):
        with patch.object(state_module, MONOTONIC_NS, return_value=ns):
            self.callbacks[JOINT_TOPIC](joint_message(values))

    def publish(self, ns):
        with patch.object(state_module, MONOTONIC_NS, return_value=ns):
            self.telemetry.publish()

        return tuple(self.channels[topic].log.call_args.args[0] for topic in (LEFT_STATE, RIGHT_STATE))

    def test_subscription_types_and_initial_unknown(self):
        self.assertEqual(set(self.callbacks), {LEFT_THRUST, RIGHT_THRUST, JOINT_TOPIC})
        self.assertEqual(
            {call.args[1]: call.args[0] for call in self.node.subscribe.call_args_list},
            {LEFT_THRUST: Double, RIGHT_THRUST: Double, JOINT_TOPIC: Model},
        )

        for data in self.publish(NOW):
            self.assertEqual(data[STATUS], UNKNOWN)
            self.assertIsNone(data[ACTUAL])
            self.assertIsNone(data[VELOCITY])
            self.assertFalse(data[FRESH])

    def test_single_side_running_and_thrust_latch(self):
        with patch.object(state_module, MONOTONIC_NS, return_value=NOW - SECOND_NS):
            self.callbacks[LEFT_THRUST](Double(data=40.0))
            self.callbacks[RIGHT_THRUST](Double(data=0.0))

        self.update(NOW - 50 * MS_NS, {LEFT_JOINT: 75.0, RIGHT_JOINT: 0.0, OTHER_JOINT: 300.0})
        left, right = self.publish(NOW)
        self.assertEqual((left[STATUS], right[STATUS]), (RUNNING, STOPPED))
        self.assertEqual((left[ACTUAL], right[ACTUAL]), (True, False))
        self.assertEqual((left[THRUST], right[THRUST]), (40.0, 0.0))
        self.assertEqual(left[AGE], 50)
        self.assertEqual(left[THRUST_AGE], 1000)
        self.assertAlmostEqual(left[SIM_S], 12.345)

        self.requested.update({LEFT: (False, NOW - SECOND_NS), RIGHT: (True, NOW - SECOND_NS)})
        self.update(NOW, {LEFT_JOINT: 0.0, RIGHT_JOINT: -75.0})
        left, right = self.publish(NOW)
        self.assertEqual((left[STATUS], right[STATUS]), (STOPPED, RUNNING))

    def test_fault_isolated_to_left_and_right(self):
        self.update(NOW, {LEFT_JOINT: 0.0, RIGHT_JOINT: 0.0})
        left, right = self.publish(NOW)
        self.assertEqual((left[STATUS], right[STATUS]), (FAULT, STOPPED))

        self.requested.update({LEFT: (False, NOW - 2 * SECOND_NS), RIGHT: (True, NOW - 2 * SECOND_NS)})
        left, right = self.publish(NOW)
        self.assertEqual((left[STATUS], right[STATUS]), (STOPPED, FAULT))

    def test_one_side_loses_telemetry(self):
        self.update(NOW - 600 * MS_NS, {LEFT_JOINT: 75.0, RIGHT_JOINT: 0.0})
        self.update(NOW, {RIGHT_JOINT: 0.0})
        left, right = self.publish(NOW)
        self.assertEqual((left[STATUS], right[STATUS]), (UNKNOWN, STOPPED))
        self.assertIsNone(left[VELOCITY])
        self.assertFalse(left[FRESH])
        self.assertEqual(left[AGE], 600)
        self.assertTrue(right[FRESH])

        self.update(NOW + 600 * MS_NS, {LEFT_JOINT: 75.0})
        left, right = self.publish(NOW + 600 * MS_NS)
        self.assertEqual((left[STATUS], right[STATUS]), (RUNNING, UNKNOWN))

    def test_start_and_stop_transition_both_sides(self):
        self.requested.update({LEFT: (True, NOW - 100 * MS_NS), RIGHT: (False, NOW - 100 * MS_NS)})
        self.update(NOW, {LEFT_JOINT: 0.0, RIGHT_JOINT: 75.0})
        left, right = self.publish(NOW)
        self.assertEqual((left[STATUS], right[STATUS]), (STARTING, STOPPING))

        self.requested.update({LEFT: (False, NOW - 100 * MS_NS), RIGHT: (True, NOW - 100 * MS_NS)})
        self.update(NOW, {LEFT_JOINT: 75.0, RIGHT_JOINT: 0.0})
        left, right = self.publish(NOW)
        self.assertEqual((left[STATUS], right[STATUS]), (STOPPING, STARTING))

    def test_real_sdk_channel_logging(self):
        telemetry = EngineTelemetry(self.controller)

        with patch.object(state_module, MONOTONIC_NS, return_value=NOW):
            telemetry.publish()
            telemetry._on_joint_state(joint_message({LEFT_JOINT: 75.0, RIGHT_JOINT: 0.0}))
            telemetry._on_thrust(Double(data=40.0), engine=LEFT)
            telemetry._on_thrust(Double(data=0.0), engine=RIGHT)
            telemetry.publish()


class EngineModelTest(unittest.TestCase):
    def test_joint_state_publisher_configuration(self):
        model = ET.parse(MODEL_PATH).getroot().find(MODEL_TAG)
        plugins = [plugin for plugin in model.findall(PLUGIN_TAG) if plugin.get(NAME_ATTR) == JOINT_STATE_PUBLISHER]
        self.assertEqual(len(plugins), 1)
        plugin = plugins[0]
        self.assertEqual(plugin.findtext(TOPIC_TAG), JOINT_TOPIC)
        self.assertEqual({joint.text for joint in plugin.findall(JOINT_TAG)}, {LEFT_JOINT, RIGHT_JOINT})
        self.assertEqual(plugin.findtext(RATE_TAG), JOINT_STATE_RATE)
