import unittest
from contextlib import contextmanager
from unittest.mock import patch

from bridge.simulation import state


TIME_MODULE = "time"
LOCK_ATTR = "_lock"
STATUS = "status"
WAITING = "waiting"
FRESH = "fresh"
STABLE = "stable_pause"
PAUSED = "paused"
ITERATIONS = "iterations"
SIM_S = "sim_s"
AGE_MS = "age_ms"
SECOND_NS = 1_000_000_000
PAUSE = (True, 506, 2_024_000_000)


class SimulationStateTest(unittest.TestCase):
    def setUp(self):
        clock = self.enterContext(patch.object(state, TIME_MODULE))
        self.now = clock.monotonic_ns
        self.now.return_value = 10 * SECOND_NS
        self.world = state.SimulationState()

    def test_waiting_and_zero_counters(self):
        self.assertEqual(self.world.snapshot(), {STATUS: WAITING, FRESH: False})
        self.world.update(False, 0, 0)
        row = self.world.snapshot()
        self.assertIs(row[FRESH], True)
        self.assertIs(row[PAUSED], False)
        self.assertEqual((row[ITERATIONS], row[SIM_S]), (0, 0.0))

    def test_only_new_packets_confirm_pause(self):
        self.world.update(*PAUSE)
        for _ in range(2):
            self.assertIs(self.world.snapshot()[STABLE], False)
        self.world.update(*PAUSE)
        self.assertIs(self.world.snapshot()[STABLE], True)
        self.world.update(True, 631, 2_524_000_000)
        self.assertIs(self.world.snapshot()[STABLE], False)
        for _ in range(2):
            self.world.update(False, 631, 2_524_000_000)
        self.assertIs(self.world.snapshot()[STABLE], False)

    def test_freshness_boundary_and_recovery(self):
        self.world.update(*PAUSE)
        self.now.return_value += SECOND_NS
        self.world.update(*PAUSE)
        self.now.return_value += SECOND_NS
        row = self.world.snapshot()
        self.assertIs(row[FRESH], True)
        self.assertIs(row[STABLE], True)
        self.assertEqual(row[AGE_MS], 1000)
        self.now.return_value += 1
        stale = self.world.snapshot()
        self.assertIs(stale[FRESH], False)
        self.assertIs(stale[STABLE], False)
        self.assertIs(stale[PAUSED], True)
        self.assertEqual((stale[ITERATIONS], stale[SIM_S]), (506, 2.024))
        self.world.update(*PAUSE)
        resumed = self.world.snapshot()
        self.assertIs(resumed[FRESH], True)
        self.assertEqual(resumed[AGE_MS], 0)
        self.assertIs(resumed[STABLE], False)
        self.world.update(*PAUSE)
        self.assertIs(self.world.snapshot()[STABLE], True)

    def test_update_commits_all_fields_before_unlock(self):
        # Фиксируем значения в момент выхода из критической секции.
        original_lock = self.world._lock
        observed = []

        @contextmanager
        def watch_unlock():
            with original_lock:
                yield
                observed.append((self.world._sample, self.world._received_ns,
                                 self.world._pause_pair))

        first_ns = self.now.return_value
        with patch.object(self.world, LOCK_ATTR, watch_unlock()):
            self.world.update(*PAUSE)
        self.now.return_value += 1
        with patch.object(self.world, LOCK_ATTR, watch_unlock()):
            self.world.update(*PAUSE)
        self.assertEqual(observed, [(PAUSE, first_ns, False), (PAUSE, first_ns + 1, True)])
