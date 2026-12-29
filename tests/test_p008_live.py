"""Проверки источников диагностической телеметрии P008."""

import json
import unittest

from tests.p008_live import (
    ENCODER_FILE, RADAR_FILE, encoder_sample, radar_sample, module_presence,
    TURNS, TARGETS, TARGET_COUNT, RANGE, AZIMUTH, FRAME, LINK_NAMES, RUDDER_LINK, RADAR_LINK, PNP_LINK,
)


class P008LiveTest(unittest.TestCase):
    def test_encoder_replay_reaches_stops_and_returns_through_neutral(self):
        fixture = json.loads(ENCODER_FILE.read_text())
        self.assertEqual(tuple(encoder_sample(fixture, step)[TURNS] for step in (0, 4, 8, 12, 16)),
                         (-1.75, 0.0, 1.75, 0.0, -1.75))

    def test_radar_replays_target_then_empty_scan(self):
        fixture = json.loads(RADAR_FILE.read_text())
        before, after = radar_sample(fixture, 0), radar_sample(fixture, 5)
        self.assertEqual(before[FRAME], RADAR_LINK)
        self.assertEqual(before[TARGET_COUNT], 1)
        self.assertEqual((before[TARGETS][0][RANGE], before[TARGETS][0][AZIMUTH]), (100.0, 0.0))
        self.assertEqual((after[TARGET_COUNT], after[TARGETS]), (0, []))

    def test_module_presence_distinguishes_unknown_and_absent(self):
        self.assertEqual(module_presence(None), dict.fromkeys(LINK_NAMES))
        self.assertEqual(module_presence({RUDDER_LINK, RADAR_LINK}),
                         {RUDDER_LINK: True, RADAR_LINK: True, PNP_LINK: False})
