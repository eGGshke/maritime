"""P008: ход рулевого вала по тестовым многооборотным отсчётам."""

import json
import unittest
from pathlib import Path


FIXTURE = Path(__file__).parent / "fixtures/p008/rudder_encoder.json"
COUNTS_PER_REVOLUTION = "counts_per_revolution"
ZERO_COUNT = "zero_count"
COUNTS = "counts"
EXPECTED_TURNS = (-1.75, -1.5, -1.0, -0.5, 0.0, 0.5, 1.0, 1.5, 1.75)
FULL_TRAVEL_TURNS = 3.5


class RudderEncoderTest(unittest.TestCase):
    def test_shaft_travel_through_neutral(self):
        fixture = json.loads(FIXTURE.read_text())
        counts_per_revolution = fixture[COUNTS_PER_REVOLUTION]
        zero_count = fixture[ZERO_COUNT]
        self.assertGreater(counts_per_revolution, 0)

        # Многооборотный отсчёт не сворачивается по модулю одного оборота.
        turns = tuple((count - zero_count) / counts_per_revolution for count in fixture[COUNTS])
        self.assertEqual(turns, EXPECTED_TURNS)
        self.assertTrue(all(left < right for left, right in zip(turns, turns[1:])))
        self.assertEqual(turns[-1] - turns[0], FULL_TRAVEL_TURNS)
        self.assertEqual(turns[len(turns) // 2], 0.0)
        self.assertEqual(turns[0], -turns[-1])
