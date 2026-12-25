import math
import unittest

from bridge.metrics.environment import EnvironmentMetrics, euler_degrees


class EnvironmentMetricsTest(unittest.TestCase):
    def test_displacement_and_return(self):
        metrics = EnvironmentMetrics()
        q = (0, 0, 0, 1)
        for i in range(101):
            result = metrics.update(i / 10, (3 * i / 100, 4 * i / 100, 0), q)
        self.assertAlmostEqual(result["window"]["displacement_m"], 5)
        self.assertAlmostEqual(result["window"]["drift_mps"], 0.5)
        metrics = EnvironmentMetrics()
        for i in range(101):
            result = metrics.update(i / 10, (min(i, 100 - i), 0, 0), q)
        self.assertEqual(result["window"]["displacement_m"], 0)

    def test_angles_and_constant_roll(self):
        angle = math.radians(5) / 2
        q = (math.sin(angle), 0, 0, math.cos(angle))
        self.assertAlmostEqual(euler_degrees(*q)[0], 5)
        self.assertAlmostEqual(euler_degrees(0, -math.sin(angle), 0, math.cos(angle))[1], -5)
        metrics = EnvironmentMetrics()
        for i in range(101):
            result = metrics.update(i / 10, (0, 0, 0), q)
        self.assertAlmostEqual(result["window"]["roll_mean_deg"], 5)
        self.assertAlmostEqual(result["window"]["roll_rms_deg"], 0)

    def test_discontinuities(self):
        metrics = EnvironmentMetrics()
        p, q = (0, 0, 0), (0, 0, 0, 1)
        metrics.update(1, p, q)
        self.assertFalse(metrics.update(1, p, q)["valid"])
        self.assertTrue(metrics.update(1.1, p, q)["valid"])
        self.assertEqual(metrics.update(3, p, q)["reason"], "pose_time_gap")
        self.assertEqual(metrics.update(0, p, q)["reason"], "pose_time_reset")
        self.assertEqual(metrics.update(.1, p, (0, 0, 0, 0))["reason"], "invalid_pose")
