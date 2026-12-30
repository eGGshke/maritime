"""Непрерывное PTZ: транспорт, регулятор и отзыв разрешения без реальной камеры."""

from dataclasses import replace
from threading import Event, Thread
from time import monotonic
from unittest import TestCase
from unittest.mock import MagicMock
from xml.etree import ElementTree as ET

from bridge.camera import MSG_VELOCITY_DIRECTION
from bridge.camera.config import AuthGate, MotionConfig, VelocityConfig
from bridge.camera.controller import PTZController
from bridge.camera.isapi import CameraError, ISAPIClient, Position, parse_capabilities
from bridge.camera.velocity import VelocityLoop
from tests.test_camera import CAP_XML, FAST_MOTION, MODEL_CAPS, RESPONSE_OK, START_POSITION, TEST_CONFIG, FakeISAPI
from tests.test_head_tracking import wait_for
from tools.head_tracking import MSG_TIMEOUT


CONTINUOUS = VelocityConfig(mode="continuous", verified=True)
MOTION = replace(FAST_MOTION, velocity=CONTINUOUS)
TARGET = (3000, 400)
UNSUPPORTED_XML = CAP_XML.replace(b"</PTZChanelCap>", b"<notSupportPTZMomentary>true</notSupportPTZMomentary></PTZChanelCap>")


class VelocityCamera(FakeISAPI):
    def __init__(self):
        super().__init__()
        self.pulses = []
        self.events = []
        self.stop_fail = False
        self.reverse_tilt = False
        self.reverse_pan = False

    def momentary(self, pan, tilt, duration):
        self.pulses.append((pan, tilt, duration))
        self.events.append("pulse")
        if self.apply_motion:
            p = self.position
            self.position = Position(p.azimuth + pan * (-1 if self.reverse_pan else 1),
                                     p.elevation + tilt * (-1 if self.reverse_tilt else 1), p.zoom)

    def move(self, position):
        self.events.append("move")
        super().move(position)

    def stop(self):
        self.events.append("stop")
        super().stop()
        if self.stop_fail:
            raise CameraError()


class VelocityContractTest(TestCase):
    def test_timed_xml_both_axes_no_zoom_and_no_infinite_motion(self):
        session = MagicMock()
        response = session.request.return_value.__enter__.return_value
        response.status_code = 200
        response.raw.read.return_value = RESPONSE_OK
        client = ISAPIClient(TEST_CONFIG, AuthGate(), session)
        client.momentary(20, -15, 450)
        args, kwargs = session.request.call_args
        self.assertEqual(args, ("PUT", "http://192.0.2.64/ISAPI/PTZCtrl/channels/1/momentary"))
        root = ET.fromstring(kwargs["data"])
        fields = {item.tag.rpartition("}")[-1]: item.text for item in root.iter() if len(item) == 0}
        self.assertEqual(fields, {"pan": "20", "tilt": "-15", "zoom": "0", "duration": "450"})
        for invalid in ((101, 0, 450), (0, 1, 501), (0, 0, 450), (1, 1, 0)):
            with self.assertRaises(ValueError):
                client.momentary(*invalid)
        self.assertEqual(session.request.call_count, 1)
        self.assertFalse(parse_capabilities(UNSUPPORTED_XML).momentary_supported)

    def test_env_validation_and_direction(self):
        config = MotionConfig.from_env({"CAM_PTZ_MODE": "continuous", "CAM_PTZ_MOMENTARY_VERIFIED": "1",
                                        "CAM_PTZ_TILT_DIRECTION": "-1", "CAM_PTZ_TILT_MAX_SPEED": "20"}).velocity
        self.assertTrue(config.verified)
        self.assertEqual((config.mode, config.directions, config.max_speed), ("continuous", (1, -1), (35, 20)))
        for bad in ({"CAM_PTZ_MODE": "raw"}, {"CAM_PTZ_MOMENTARY_VERIFIED": "yes"},
                    {"CAM_PTZ_PULSE_MS": "501"}, {"CAM_PTZ_CONTROL_HZ": "2"},
                    {"CAM_PTZ_TILT_DIRECTION": "0"}, {"CAM_PTZ_PAN_MAX_SPEED": "2"},
                    {"CAM_PTZ_POSITION_KP": "nan"}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                MotionConfig.from_env(bad)

    def test_velocity_ramp_limits_tilt_reverse_and_neutral(self):
        loop = VelocityLoop(CONTINUOUS, 4)
        self.assertEqual(loop.plan(START_POSITION, TARGET, MODEL_CAPS.ranges, 10), (20, 20))
        loop.record(START_POSITION, (20, 20), 10)
        position = Position(2700, 137, 10)
        self.assertTrue(loop.observe(position, 10.2))
        self.assertEqual(loop.plan(position, TARGET, MODEL_CAPS.ranges, 10.2), (35, 25))
        self.assertEqual(loop.plan(position, (2700, 0), MODEL_CAPS.ranges, 10.2), (0, 0))
        loop.reset()
        self.assertEqual(loop.plan(position, (2700, 0), MODEL_CAPS.ranges, 11), (0, -20))
        self.assertEqual(loop.plan(position, position.values()[:2], MODEL_CAPS.ranges, 11), (0, 0))
        self.assertEqual(loop.plan(Position(3550, 900, 10), (9999, 9999), MODEL_CAPS.ranges, 11), (0, 0))


class VelocityControllerTest(TestCase):
    def controller(self, camera, motion=MOTION):
        control = PTZController(camera, AuthGate(), motion)
        control.start()
        self.addCleanup(control.close)
        self.assertTrue(wait_for(lambda: control.snapshot().position is not None))
        return control

    def test_continuous_two_pulses_without_stop_then_deadline_stop(self):
        camera = VelocityCamera()
        control = self.controller(camera)
        lease, _ = control.arm_tracking()
        for _ in range(2):
            result = control.track(*TARGET, lease, monotonic() + 0.5)
            self.assertEqual(result.code, "accepted")
        self.assertEqual(camera.events, ["pulse", "pulse"])
        self.assertTrue(all(0 < pulse[2] <= 450 for pulse in camera.pulses))
        self.assertTrue(all(pulse[0] > 0 and pulse[1] > 0 for pulse in camera.pulses))
        self.assertTrue(wait_for(lambda: camera.stops == 1))
        self.assertFalse(control.tracking_state(lease)[1])
        self.assertEqual(control.track(*TARGET, lease, monotonic() + 0.5).code, "cancelled")
        self.assertEqual(len(camera.pulses), 2)

    def test_expired_pulse_does_not_cancel_fresh_tracking_lease(self):
        camera = VelocityCamera()
        control = self.controller(camera, replace(MOTION, velocity=replace(CONTINUOUS, pulse_ms=250)))
        lease, _ = control.arm_tracking()
        self.assertEqual(control.track(*TARGET, lease, monotonic() + 0.5).code, "accepted")
        pulse_end = control.velocity_deadline
        Event().wait(0.15)
        self.assertTrue(control.tracking_state(lease, monotonic() + 0.5)[1])
        self.assertTrue(wait_for(lambda: monotonic() >= pulse_end))
        self.assertEqual(camera.events, ["pulse"])
        self.assertEqual(control.track(*TARGET, lease, monotonic() + 0.5).code, "accepted")
        self.assertEqual(camera.events, ["pulse", "pulse"])
        self.assertTrue(wait_for(lambda: camera.stops == 1))
        state, active, _ = control.tracking_state(lease, monotonic() + 0.5)
        self.assertFalse(active)
        self.assertEqual(state.tracking_error, MSG_TIMEOUT)
        self.assertEqual(control.track(*TARGET, lease, monotonic() + 0.5).code, "cancelled")

    def test_pan_both_directions_after_reversal(self):
        camera = VelocityCamera()
        control = self.controller(camera)
        lease, _ = control.arm_tracking()
        self.assertEqual(control.track(3000, START_POSITION.elevation, lease, monotonic() + 0.5).code, "accepted")
        self.assertGreater(camera.pulses[0][0], 0)
        results = []
        worker = Thread(target=lambda: results.append(control.track(2400, START_POSITION.elevation, lease, monotonic() + 0.5)),
                        daemon=True)
        worker.start()
        deadline = monotonic() + 2
        while worker.is_alive() and monotonic() < deadline:
            self.assertTrue(control.tracking_state(lease, monotonic() + 0.5)[1])
            worker.join(0.1)
        self.assertFalse(worker.is_alive())
        self.assertEqual(results[0].code, "accepted")
        self.assertTrue(control.tracking_state(lease, monotonic() + 0.5)[1])
        self.assertEqual(control.track(2400, START_POSITION.elevation, lease, monotonic() + 0.5).code, "accepted")
        self.assertLess(camera.pulses[-1][0], 0)
        self.assertEqual(camera.events, ["pulse", "stop", "pulse"])

    def test_verification_required_but_manual_still_works(self):
        for config, caps in ((replace(CONTINUOUS, verified=False), MODEL_CAPS),
                             (CONTINUOUS, replace(MODEL_CAPS, momentary_supported=False))):
            camera = VelocityCamera()
            camera.capabilities = lambda: caps
            control = self.controller(camera, replace(MOTION, velocity=config))
            lease, state = control.arm_tracking()
            self.assertIsNone(lease)
            self.assertFalse(state.available)
            self.assertTrue(control.manual("up").success)
            self.assertEqual(camera.pulses, [])

    def test_tilt_direction_mismatch_stops_without_another_pulse(self):
        camera = VelocityCamera()
        camera.reverse_tilt = True
        control = self.controller(camera)
        lease, _ = control.arm_tracking()
        self.assertEqual(control.track(*TARGET, lease, monotonic() + 0.5).code, "accepted")
        self.assertEqual(control.track(*TARGET, lease, monotonic() + 0.5).code, "unknown")
        self.assertTrue(wait_for(lambda: camera.events == ["pulse", "stop"]))
        self.assertFalse(control.tracking_state(lease)[1])
        self.assertEqual(control.tracking_state(lease)[0].tracking_error, MSG_VELOCITY_DIRECTION[1])

    def test_pan_direction_mismatch_reports_axis_and_requires_new_lease(self):
        camera = VelocityCamera()
        camera.reverse_pan = True
        control = self.controller(camera)
        lease, _ = control.arm_tracking()
        self.assertEqual(control.track(*TARGET, lease, monotonic() + 0.5).code, "accepted")
        self.assertEqual(control.track(*TARGET, lease, monotonic() + 0.5).code, "unknown")
        self.assertTrue(wait_for(lambda: camera.events == ["pulse", "stop"]))
        state, active, _ = control.tracking_state(lease, monotonic() + 0.5)
        self.assertFalse(active)
        self.assertEqual(state.tracking_error, MSG_VELOCITY_DIRECTION[0])

    def test_manual_preemption_stops_before_absolute_move(self):
        camera = VelocityCamera()
        control = self.controller(camera)
        lease, _ = control.arm_tracking()
        self.assertEqual(control.track(*TARGET, lease, monotonic() + 0.5).code, "accepted")
        self.assertTrue(control.manual("down").success)
        self.assertEqual(camera.events, ["pulse", "stop", "move"])
        self.assertFalse(control.tracking_state(lease)[1])

    def test_release_and_failed_stop_latch_until_explicit_stop(self):
        camera = VelocityCamera()
        control = self.controller(camera)
        lease, _ = control.arm_tracking()
        self.assertEqual(control.track(*TARGET, lease, monotonic() + 0.5).code, "accepted")
        camera.stop_fail = True
        control.disarm_tracking(lease)
        self.assertTrue(wait_for(lambda: control.velocity_fault))
        self.assertFalse(control.manual("left").success)
        self.assertIsNone(control.arm_tracking()[0])
        camera.stop_fail = False
        self.assertTrue(control.manual("stop").success)
        self.assertTrue(control.manual("right").success)
        self.assertEqual(camera.events, ["pulse", "stop", "stop", "move"])
