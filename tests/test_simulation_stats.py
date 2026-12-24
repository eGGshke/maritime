import unittest
from functools import partial
from unittest.mock import patch

from gz.msgs10.world_stats_pb2 import WorldStatistics

from bridge.simulation import state
from bridge.simulation.state import SimulationState
from bridge.simulation.stats import on_stats


STABLE_PAUSE = "stable_pause"
ITERATIONS = "iterations"
SIM_S = "sim_s"
PAUSED = "paused"
TIME_MODULE = "time"
AGE_MS = "age_ms"


class RecordingState(SimulationState):
    def __init__(self):
        super().__init__()
        self.updates = []

    def update(self, paused, iterations, sim_time_ns):
        self.updates.append((paused, iterations, sim_time_ns))
        super().update(paused, iterations, sim_time_ns)


class SimulationStatsTest(unittest.TestCase):
    def setUp(self):
        self.state = RecordingState()
        self.callback = partial(on_stats, state=self.state)

    def test_reads_sim_time_as_integer_nanoseconds(self):
        msg = WorldStatistics(paused=False, iterations=381)
        msg.header.stamp.sec = 99
        msg.real_time.sec = 42
        msg.sim_time.sec = 1
        msg.sim_time.nsec = 524_000_007
        self.callback(msg)
        self.assertEqual(self.state.updates, [(False, 381, 1_524_000_007)])
        self.assertIs(type(self.state.updates[0][2]), int)

    def test_two_identical_packets_confirm_pause(self):
        clock = self.enterContext(patch.object(state, TIME_MODULE))
        clock.monotonic_ns.return_value = 1_000_000_000
        msg = WorldStatistics(paused=True, iterations=506)
        msg.sim_time.sec = 2
        msg.sim_time.nsec = 24_000_000
        self.callback(msg)
        clock.monotonic_ns.return_value += 200_000_000
        first = self.state.snapshot()
        self.assertIs(first[STABLE_PAUSE], False)
        self.assertEqual(first[AGE_MS], 200)
        self.callback(msg)
        second = self.state.snapshot()
        self.assertIs(second[STABLE_PAUSE], True)
        self.assertEqual(second[AGE_MS], 0)
        self.assertEqual(self.state.updates, [(True, 506, 2_024_000_000)] * 2)

    def test_reset_to_zero_replaces_previous_sample(self):
        msg = WorldStatistics(paused=True, iterations=250)
        msg.sim_time.sec = 1
        self.callback(msg)
        self.callback(WorldStatistics())
        row = self.state.snapshot()
        self.assertEqual((row[ITERATIONS], row[SIM_S]), (0, 0.0))
        self.assertIs(row[PAUSED], False)
        self.assertIs(row[STABLE_PAUSE], False)
        self.assertEqual(len(self.state.updates), 2)
