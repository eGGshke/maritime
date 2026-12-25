import unittest
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import Mock, patch

from bridge.environment.adapter import AdapterObservation, AdapterResult
from bridge.environment.controller import EnvironmentController
from bridge.environment.state import EnvironmentState
from bridge.environment import telemetry as telemetry_module


SESSION = 'environment-test-session'
CLIENT, OTHER_CLIENT = 42, 43
FRESH, PAUSED, SIM_S = 'fresh', 'paused', 'sim_s'
FACTORS, STATUS, REASON = 'factors', 'status', 'reason'
BASELINE, REQUESTED, OBSERVED = 'baseline', 'requested', 'observed'
SOURCE, AGE_MS, OPERATION_ID = 'source', 'age_ms', 'operation_id'
OBSERVATION_REASON = 'observation_reason'
RESULT, VALUES, TARGET = 'result', 'values', 'target'
SESSION_ID, CLIENT_ID = 'session_id', 'client_id'
RECEIVED_MS, LATENCY_MS = 'received_ms', 'latency_ms'
WIND, CURRENT, WAVES, LIGHT = 'wind', 'current', 'waves', 'light'
PHYSICS, VISUAL = 'physics', 'visual'
SET, RESET = 'set', 'reset'
ACCEPTED, STALE, BUSY, REJECTED, UNSUPPORTED = 'accepted', 'stale', 'busy', 'rejected', 'unsupported'
IDLE, PENDING, CONFIRMED, UNVERIFIED, FAILED, UNKNOWN = (
    'idle', 'pending', 'confirmed', 'unverified', 'failed', 'unknown',
)
WORLD_STALE, WORLD_PAUSED = 'world_stale', 'world_paused'
OPERATION_BUSY, OPERATION_TIMEOUT = 'operation_busy', 'operation_timeout'
BASELINE_UNKNOWN, NO_ADAPTER = 'baseline_unknown', 'no_adapter'
CONTROLLER_CLOSED = 'controller_closed'
MISSING_CONFIRMATION = 'missing_confirmation'
CANCEL_FAILED = 'cancel_failed'
OBSERVATION_INCOMPLETE = 'observation_incomplete'
SOURCE_WIND = '/test/wind'
SOURCE_PHYSICS = '/test/waves/physics'
SOURCE_VISUAL = '/test/waves/visual'
ADAPTER_REFUSAL = 'adapter_refusal'
EAST, NORTH = 'east_mps', 'north_mps'
HEIGHT, PERIOD, DIRECTION = 'height_m', 'period_s', 'direction_deg'
WIND_BASELINE = {EAST: 0.0, NORTH: 0.0}
WIND_VALUES = {EAST: 12.0, NORTH: 16.0}
OTHER_WIND_VALUES = {EAST: 3.0, NORTH: 4.0}
CURRENT_VALUES = {EAST: 0.5, NORTH: 0.0}
WAVE_BASELINE = {HEIGHT: 0.3, PERIOD: 5.0, DIRECTION: 0.0}
WAVE_VALUES = {HEIGHT: 2.0, PERIOD: 10.0, DIRECTION: 90.0}
LIGHT_VALUES = {'diffuse_scale': 0.5}
READY_WORLD = {FRESH: True, PAUSED: False, SIM_S: 12.0}
WAITING_WORLD = {FRESH: False}
PAUSED_WORLD = {FRESH: True, PAUSED: True, SIM_S: 12.0}
STALE_WORLD = {FRESH: False, PAUSED: False, SIM_S: 12.0}

NS_PER_MS = 1_000_000
NS_PER_S = 1_000_000_000
TIMEOUT_NS = 3 * NS_PER_S
STATE_INTERVAL_NS = 200 * NS_PER_MS
CALL_TIMEOUT_S = 2
CHANNEL_METHOD = 'Channel'
STATE_TOPIC = '/sim/environment/state'
EVENTS_TOPIC = '/sim/environment/events'


class Clock:
    def __init__(self):
        self.now_ns = 10 * NS_PER_S

    def __call__(self):
        return self.now_ns

    def advance(self, nanoseconds):
        self.now_ns += nanoseconds


class EnvironmentControllerTest(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.world = Mock()
        self.world.snapshot.return_value = READY_WORLD
        self.state = EnvironmentState(SESSION, clock_ns=self.clock)
        self.state.set_baseline(WIND, WIND_BASELINE)
        self.state.set_baseline(WAVES, WAVE_BASELINE)
        self.adapters = {target: Mock() for target in (WIND, CURRENT, WAVES)}

        for adapter in self.adapters.values():
            adapter.poll.return_value = None

        self.controller = EnvironmentController(
            SESSION, self.world, self.state, self.adapters,
            timeout_ns=TIMEOUT_NS, clock_ns=self.clock,
        )

    def factor(self, target=WIND):
        return self.controller.snapshot()[FACTORS][target]

    def accept(self, target=WIND, values=WIND_VALUES, action=SET):
        reply = self.controller.command(CLIENT, target, action, values)
        self.assertEqual(reply.result, ACCEPTED)
        self.assertIsInstance(reply.operation_id, str)
        self.assertIsNone(reply.reason)
        return reply.operation_id

    def complete(self, operation_id, target=WIND, values=WIND_VALUES):
        self.adapters[target].poll.return_value = AdapterResult(
            operation_id, CONFIRMED, (AdapterObservation(values, SOURCE_WIND),)
        )
        self.controller.tick()

    def test_denials_do_not_dispatch(self):
        cases = (
            (WAITING_WORLD, WIND, WIND_VALUES, STALE, WORLD_STALE),
            (STALE_WORLD, WIND, WIND_VALUES, STALE, WORLD_STALE),
            (PAUSED_WORLD, WIND, WIND_VALUES, PAUSED, WORLD_PAUSED),
            (READY_WORLD, LIGHT, LIGHT_VALUES, UNSUPPORTED, NO_ADAPTER),
            (READY_WORLD, CURRENT, CURRENT_VALUES, UNSUPPORTED, BASELINE_UNKNOWN),
        )

        for world, target, values, result, reason in cases:
            with self.subTest(target=target, reason=reason):
                self.world.snapshot.return_value = world
                reply = self.controller.command(CLIENT, target, SET, values)
                self.assertEqual((reply.result, reply.reason, reply.operation_id), (result, reason, None))
                self.controller.tick()
                self.assertEqual(self.factor(target)[STATUS], IDLE)

        for adapter in self.adapters.values():
            adapter.start.assert_not_called()

    def test_admission_completion_and_events(self):
        operation_id = self.accept()
        row = self.factor()
        self.assertEqual(row[STATUS], PENDING)
        self.assertEqual(row[REQUESTED], WIND_VALUES)
        self.assertIsNone(row[OBSERVED])
        self.adapters[WIND].start.assert_not_called()

        reply = self.controller.command(OTHER_CLIENT, WAVES, SET, WAVE_VALUES)
        self.assertEqual((reply.result, reply.reason, reply.operation_id), (BUSY, OPERATION_BUSY, None))

        self.controller.tick()
        operation = self.adapters[WIND].start.call_args.args[0]
        self.assertEqual(operation.operation_id, operation_id)
        self.assertEqual(operation.values, WIND_VALUES)
        self.assertEqual(operation.deadline_ns - operation.received_ns, TIMEOUT_NS)
        self.controller.tick()
        self.assertEqual(self.factor()[STATUS], PENDING)
        self.clock.advance(100 * NS_PER_MS)
        self.complete(operation_id)

        row = self.factor()
        self.assertEqual(row[STATUS], CONFIRMED)
        self.assertEqual(row[OBSERVED], WIND_VALUES)
        self.assertEqual(row[SOURCE], SOURCE_WIND)
        self.assertEqual(row[BASELINE], WIND_BASELINE)
        events = self.controller.drain_events()
        self.assertEqual([event[RESULT] for event in events], [ACCEPTED, BUSY, CONFIRMED])
        self.assertEqual([event[OPERATION_ID] for event in events], [operation_id, None, operation_id])
        self.assertEqual(events[0][RECEIVED_MS], 0)
        self.assertEqual(events[2][LATENCY_MS], 100)
        self.assertEqual(events[2][SESSION_ID], SESSION)
        self.assertEqual(events[1][CLIENT_ID], OTHER_CLIENT)
        self.assertEqual(self.controller.drain_events(), [])
        self.assertNotEqual(self.accept(WAVES, WAVE_VALUES), operation_id)

    def test_concurrent_commands_have_one_winner(self):
        barrier = Barrier(2, timeout=CALL_TIMEOUT_S)

        def send(client, target, values):
            barrier.wait()
            return self.controller.command(client, target, SET, values)

        with ThreadPoolExecutor(max_workers=2) as pool:
            first = pool.submit(send, CLIENT, WIND, WIND_VALUES)
            second = pool.submit(send, OTHER_CLIENT, WAVES, WAVE_VALUES)
            replies = (first.result(CALL_TIMEOUT_S), second.result(CALL_TIMEOUT_S))

        self.assertCountEqual([reply.result for reply in replies], [ACCEPTED, BUSY])
        self.controller.tick()
        self.assertEqual(sum(adapter.start.call_count for adapter in self.adapters.values()), 1)

    def test_pause_before_dispatch_does_not_restart(self):
        self.accept()
        self.world.snapshot.return_value = PAUSED_WORLD
        self.controller.tick()
        self.assertEqual((self.factor()[STATUS], self.factor()[REASON]), (FAILED, WORLD_PAUSED))

        self.world.snapshot.return_value = READY_WORLD
        self.controller.tick()
        self.adapters[WIND].start.assert_not_called()
        self.adapters[WIND].cancel.assert_not_called()

    def test_stale_after_dispatch_cancels(self):
        operation_id = self.accept()
        self.controller.tick()
        self.world.snapshot.return_value = STALE_WORLD
        self.controller.tick()
        self.assertEqual((self.factor()[STATUS], self.factor()[REASON]), (UNKNOWN, WORLD_STALE))
        self.adapters[WIND].cancel.assert_called_once_with(operation_id)

        self.world.snapshot.return_value = READY_WORLD
        self.controller.tick()
        self.adapters[WIND].start.assert_called_once()

    def test_timeout_and_late_result(self):
        first_id = self.accept()
        self.controller.tick()
        self.clock.advance(TIMEOUT_NS - 1)
        self.controller.tick()
        self.assertEqual(self.factor()[STATUS], PENDING)
        self.clock.advance(1)
        self.controller.tick()
        self.assertEqual((self.factor()[STATUS], self.factor()[REASON]), (UNKNOWN, OPERATION_TIMEOUT))
        self.adapters[WIND].cancel.assert_called_once_with(first_id)
        self.controller.tick()
        self.adapters[WIND].start.assert_called_once()

        second_id = self.accept(values=OTHER_WIND_VALUES)
        self.assertNotEqual(first_id, second_id)
        self.controller.tick()
        self.complete(first_id)
        self.assertEqual(self.factor()[OPERATION_ID], second_id)
        self.assertEqual(self.factor()[STATUS], PENDING)
        self.assertIsNone(self.factor()[OBSERVED])
        self.complete(second_id, values=OTHER_WIND_VALUES)
        self.assertEqual(self.factor()[STATUS], CONFIRMED)
        self.assertEqual(self.factor()[OBSERVED], OTHER_WIND_VALUES)

    def test_explicit_refusal_and_unverified_result(self):
        first_id = self.accept()
        self.controller.tick()
        self.adapters[WIND].poll.return_value = AdapterResult(first_id, FAILED, reason=ADAPTER_REFUSAL)
        self.controller.tick()
        self.assertEqual((self.factor()[STATUS], self.factor()[REASON]), (FAILED, ADAPTER_REFUSAL))

        second_id = self.accept()
        self.controller.tick()
        self.adapters[WIND].poll.return_value = AdapterResult(second_id, CONFIRMED)
        self.controller.tick()
        self.assertEqual((self.factor()[STATUS], self.factor()[REASON]), (UNVERIFIED, MISSING_CONFIRMATION))

    def test_waves_need_both_observation_channels(self):
        operation_id = self.accept(WAVES, WAVE_VALUES)
        self.controller.tick()
        self.adapters[WAVES].poll.return_value = AdapterResult(
            operation_id, CONFIRMED, (AdapterObservation(WAVE_VALUES, SOURCE_PHYSICS, PHYSICS),)
        )
        self.controller.tick()
        self.assertEqual(self.factor(WAVES)[STATUS], UNVERIFIED)
        self.assertEqual(self.factor(WAVES)[OBSERVED], {PHYSICS: WAVE_VALUES, VISUAL: None})

    def test_repeated_reset_uses_original_baseline(self):
        self.assertFalse(self.state.set_baseline(WIND, WIND_VALUES))
        operation_id = self.accept()
        self.controller.tick()
        self.complete(operation_id)

        for _ in range(2):
            operation_id = self.accept(values=None, action=RESET)
            self.controller.tick()
            operation = self.adapters[WIND].start.call_args.args[0]
            self.assertEqual(operation.values, WIND_BASELINE)
            self.complete(operation_id, values=WIND_BASELINE)
            self.assertEqual(self.factor()[BASELINE], WIND_BASELINE)
            self.assertEqual(self.factor()[REQUESTED], WIND_BASELINE)
            self.assertEqual(self.factor()[OBSERVED], WIND_BASELINE)

    def test_wave_observation_ages_and_snapshot_isolation(self):
        self.state.observe(WAVES, WAVE_VALUES, SOURCE_PHYSICS, channel=PHYSICS)
        self.clock.advance(100 * NS_PER_MS)
        self.state.observe(WAVES, {HEIGHT: 1.0}, SOURCE_VISUAL, channel=VISUAL)
        self.clock.advance(50 * NS_PER_MS)
        row = self.factor(WAVES)
        self.assertEqual(row[AGE_MS], {PHYSICS: 150, VISUAL: 50})
        self.assertEqual(row[SOURCE], {PHYSICS: SOURCE_PHYSICS, VISUAL: SOURCE_VISUAL})
        self.assertEqual(row[OBSERVED][VISUAL], {HEIGHT: 1.0, PERIOD: None, DIRECTION: None})
        self.assertEqual(row[OBSERVATION_REASON][VISUAL], OBSERVATION_INCOMPLETE)
        row[OBSERVED][PHYSICS][HEIGHT] = 100.0
        row[BASELINE][HEIGHT] = 100.0
        self.assertEqual(self.factor(WAVES)[OBSERVED][PHYSICS], WAVE_VALUES)
        self.assertEqual(self.state.baseline(WAVES), WAVE_BASELINE)

    def test_cancel_failure_blocks_further_dispatch(self):
        self.accept()
        self.controller.tick()
        self.adapters[WIND].cancel.side_effect = RuntimeError
        self.clock.advance(TIMEOUT_NS)
        self.controller.tick()
        reply = self.controller.command(CLIENT, WAVES, SET, WAVE_VALUES)
        self.assertEqual((reply.result, reply.reason), (UNSUPPORTED, CANCEL_FAILED))
        self.controller.tick()
        self.adapters[WAVES].start.assert_not_called()

    def test_close_cancels_active_operation_and_releases_adapters(self):
        operation_id = self.accept()
        self.controller.tick()
        self.controller.close()
        self.adapters[WIND].cancel.assert_called_once_with(operation_id)
        self.assertEqual((self.factor()[STATUS], self.factor()[REASON]), (UNKNOWN, CONTROLLER_CLOSED))
        for adapter in self.adapters.values():
            adapter.close.assert_called_once_with()

        reply = self.controller.command(CLIENT, WIND, SET, WIND_VALUES)
        self.assertEqual((reply.result, reply.reason), (REJECTED, CONTROLLER_CLOSED))
        self.controller.tick()
        self.adapters[WIND].start.assert_called_once()


class EnvironmentTelemetryTest(unittest.TestCase):
    def test_state_period_and_event_delivery(self):
        clock = Clock()
        controller = Mock()
        sample = {SESSION_ID: SESSION, FACTORS: {}}
        event = {RESULT: ACCEPTED, TARGET: WIND, VALUES: WIND_VALUES}
        controller.snapshot.return_value = sample
        controller.drain_events.side_effect = ([], [event], [])
        state_channel, events_channel = Mock(), Mock()

        with patch.object(telemetry_module.foxglove, CHANNEL_METHOD,
                          side_effect=(state_channel, events_channel)) as channel:
            telemetry = telemetry_module.EnvironmentTelemetry(controller, clock_ns=clock)
        self.assertEqual([item.args[0] for item in channel.call_args_list], [STATE_TOPIC, EVENTS_TOPIC])

        telemetry.publish()
        state_channel.log.assert_called_once_with(sample)
        clock.advance(STATE_INTERVAL_NS - 1)
        telemetry.publish()
        state_channel.log.assert_called_once_with(sample)
        events_channel.log.assert_called_once_with(event)

        clock.advance(1)
        telemetry.publish()
        self.assertEqual(state_channel.log.call_count, 2)
        events_channel.log.assert_called_once_with(event)
