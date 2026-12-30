"""Модель удержания проверяется без ROS2, MAVROS и реальных приводов."""

import unittest
from pathlib import Path
import json

from tools.actuators.controller import Controller, Settings, Command
from tools.maritime_bridge import ALLOWED_SERVICES

RUDDER = "rudder"
SERVO = "servo"
LEFT = "left"
RIGHT = "right"
CENTER = "center"
HOLD = "hold"
TOKEN = "gesture-1"
OTHER = "gesture-2"
START = 100.0
ENABLED = {"ROS_ACTUATOR_ENABLE": "1"}
ROOT = Path(__file__).resolve().parents[1]
SERVICE = "/maritime/actuators/control"
LAYOUTS = (ROOT / "foxglove/Maritime.json", ROOT / "lichtblick/Maritime.json",
           ROOT / "foxglove/MAVLink.json", ROOT / "lichtblick/ROS2.json")
RUDDER_PANEL = "maritime.actuators.Rudder!ros2Rudder"
SERVO_PANEL = "maritime.actuators.Servo!ros2Servo"
OLD_PANELS = {"CallService!ros2Rudder", "CallService!ros2Servo"}


class ControlTest(unittest.TestCase):
    def setUp(self):
        self.controller = Controller(Settings.load(ENABLED))

    def request(self, target=RUDDER, token=TOKEN, action=LEFT, now=START, available=True):
        return self.controller.request(target, token, action, now, available)[0]

    def test_default_is_disabled_and_never_moves_on_start(self):
        self.controller = Controller(Settings.load({}))
        self.assertFalse(self.request())
        self.assertFalse(self.request(action=CENTER))
        self.assertIsNone(self.controller.next_command(START))
        self.assertTrue(self.controller.idle)

    def test_both_channels_and_directions(self):
        for name, channel in ((RUDDER, 1), (SERVO, 9)):
            for direction, pwm in ((LEFT, 500), (RIGHT, 2500)):
                with self.subTest(name=name, direction=direction):
                    self.controller = Controller(Settings.load(ENABLED))
                    self.assertTrue(self.request(name, action=direction))
                    self.assertEqual(self.controller.next_command(START), Command(name, direction, channel, pwm))
                    self.controller.complete(True, START + 0.01)
                    self.assertTrue(self.request(name, action=HOLD, now=START + 0.4))
                    self.assertIsNone(self.controller.next_command(START + 0.7))
                    self.assertTrue(self.request(name, action=CENTER, now=START + 0.8))
                    self.assertEqual(self.controller.next_command(START + 0.8), Command(name, CENTER, channel, 1500))
                    self.controller.complete(True, START + 0.9)
                    self.assertTrue(self.controller.idle)

    def test_watchdog_centers_and_old_token_cannot_restart(self):
        self.assertTrue(self.request())
        self.controller.next_command(START)
        self.controller.complete(True, START + 0.1)
        self.assertEqual(self.controller.next_command(START + 0.61), Command(RUDDER, CENTER, 1, 1500))
        self.controller.complete(True, START + 0.7)
        self.assertFalse(self.request(action=HOLD, now=START + 0.8))
        self.assertFalse(self.request(action=LEFT, now=START + 0.8))
        self.assertTrue(self.controller.idle)
        self.assertTrue(self.request(token=OTHER, action=RIGHT, now=START + 0.9))
        self.assertTrue(self.request(action=CENTER, now=START + 0.91))
        self.assertEqual(self.controller.next_command(START + 0.92), Command(RUDDER, RIGHT, 1, 2500))

    def test_release_before_start_is_not_replayed(self):
        self.assertTrue(self.request(action=CENTER))
        self.assertFalse(self.request(now=START + 0.01))
        self.assertIsNone(self.controller.next_command(START + 0.02))

    def test_release_while_movement_inflight_and_failed_center(self):
        self.assertTrue(self.request())
        self.assertEqual(self.controller.next_command(START), Command(RUDDER, LEFT, 1, 500))
        self.assertTrue(self.request(action=CENTER, now=START + 0.1))
        self.assertIsNone(self.controller.next_command(START + 0.1))
        self.controller.complete(True, START + 0.2)
        self.assertEqual(self.controller.next_command(START + 0.2), Command(RUDDER, CENTER, 1, 1500))
        self.controller.complete(False, START + 0.3)
        self.assertFalse(self.request(token=OTHER, now=START + 0.4))
        self.assertIsNone(self.controller.next_command(START + 0.9))
        self.assertEqual(self.controller.next_command(START + 1.4), Command(RUDDER, CENTER, 1, 1500))
        self.controller.complete(True, START + 1.5)
        self.assertTrue(self.controller.idle)

    def test_failed_movement_only_retries_center(self):
        self.assertTrue(self.request())
        self.controller.next_command(START)
        self.controller.complete(False, START + 0.1)
        self.assertFalse(self.request(action=HOLD, now=START + 0.11))
        self.assertEqual(self.controller.next_command(START + 0.2), Command(RUDDER, CENTER, 1, 1500))

    def test_mavros_loss_cancels_hold_and_prevents_replay(self):
        self.assertTrue(self.request())
        self.controller.next_command(START)
        self.controller.complete(True, START + 0.1)
        self.assertFalse(self.request(action=HOLD, now=START + 0.2, available=False))
        self.assertIsNone(self.controller.next_command(START + 0.2, available=False))
        self.assertEqual(self.controller.next_command(START + 0.3), Command(RUDDER, CENTER, 1, 1500))
        self.controller.complete(True, START + 0.4)
        self.assertFalse(self.request(action=HOLD, now=START + 0.5))

    def test_serializes_command_long_and_prioritizes_center(self):
        self.assertTrue(self.request())
        self.assertEqual(self.controller.next_command(START), Command(RUDDER, LEFT, 1, 500))
        self.assertTrue(self.request(SERVO, OTHER, RIGHT, START + 0.1))
        self.assertTrue(self.request(action=CENTER, now=START + 0.2))
        self.controller.complete(True, START + 0.2)
        self.assertEqual(self.controller.next_command(START + 0.2), Command(RUDDER, CENTER, 1, 1500))
        self.controller.complete(True, START + 0.3)
        self.assertEqual(self.controller.next_command(START + 0.3), Command(SERVO, RIGHT, 9, 2500))
        self.controller.complete(True, START + 0.4)
        self.controller.stop(START + 0.4)
        self.assertEqual(self.controller.next_command(START + 0.4), Command(SERVO, CENTER, 9, 1500))

    def test_invalid_configuration_and_inverted_direction(self):
        for invalid in ({"ROS_RUDDER_CHANNEL": "9"}, {"ROS_SERVO_PWM_CENTER": "2500"},
                        {"ROS_RUDDER_PWM_LEFT": "400"}, {"ROS_ACTUATOR_LEASE_MS": "0"}):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                Settings.load({**ENABLED, **invalid})
        self.controller = Controller(Settings.load({**ENABLED, "ROS_RUDDER_PWM_LEFT": "2500", "ROS_RUDDER_PWM_RIGHT": "500"}))
        self.assertTrue(self.request())
        self.assertEqual(self.controller.next_command(START), Command(RUDDER, LEFT, 1, 2500))


class LayoutTest(unittest.TestCase):
    def test_all_ros2_layouts_use_extension(self):
        for path in LAYOUTS:
            with self.subTest(path=path):
                data = json.loads(path.read_text())
                configs = data["configById"]
                self.assertTrue({RUDDER_PANEL, SERVO_PANEL} <= set(configs))
                self.assertFalse(OLD_PANELS & set(configs))
                self.assertNotIn("serviceName", configs[RUDDER_PANEL])
                self.assertNotIn("serviceName", configs[SERVO_PANEL])
                for name in (RUDDER_PANEL, SERVO_PANEL):
                    self.assertIn(name, json.dumps(configs[data["layout"]]))
        self.assertIn(SERVICE, ALLOWED_SERVICES["ros2"])
