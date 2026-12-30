"""P005: имитация ISAPI и кадров без доступа к камере."""

from dataclasses import replace
from io import BytesIO
from threading import Event, Thread
from time import monotonic
import unittest
from unittest.mock import MagicMock
from xml.etree import ElementTree as ET

from bridge.camera.config import AuthGate, CameraConfig, MotionConfig
from bridge.camera.controller import PTZController, goal_for
from bridge.camera.isapi import (AuthorizationError, CameraError, Capabilities, ISAPIClient, Position, RejectedError,
                                 confirm_response, parse_capabilities, parse_status)
from bridge.camera.video import Frame, Latest, authorization_failure, encode_jpeg


CAP_XML = b'''<PTZChanelCap xmlns="http://www.hikvision.com/ver20/XMLSchema"><AbsoluteHigh>
<azimuth min="0" max="3550"/><elevation min="0" max="900"/><absoluteZoom min="10" max="40"/>
</AbsoluteHigh></PTZChanelCap>'''
RANGE_XML = b'''<PTZChanelCap><AbsolutePanTiltPositionSpace><XRange><Min>20</Min><Max>3500</Max></XRange>
<YRange><Min>0.000</Min><Max>1.000</Max></YRange></AbsolutePanTiltPositionSpace>
<AbsoluteZoomPositionSpace><ZRange><Min>10</Min><Max>30</Max></ZRange></AbsoluteZoomPositionSpace>
<notSupportPTZContinuous>true</notSupportPTZContinuous></PTZChanelCap>'''
STATUS_XML = b'''<PTZStatus xmlns="http://www.hikvision.com/ver20/XMLSchema"><AbsoluteHigh>
<elevation>117</elevation><azimuth>2680</azimuth><absoluteZoom>10</absoluteZoom></AbsoluteHigh></PTZStatus>'''
RESPONSE_OK = b'<ResponseStatus><statusCode>1</statusCode><statusString>OK</statusString></ResponseStatus>'
RESPONSE_BAD = b'<ResponseStatus><statusCode>4</statusCode><statusString>Invalid Operation</statusString></ResponseStatus>'
RESPONSE_AUTH = b'<ResponseStatus><statusCode>4</statusCode><subStatusCode>userLocked</subStatusCode></ResponseStatus>'
INVALID_XML = b'<html>login</html>'
START_POSITION = Position(2680, 117, 10)
MODEL_CAPS = Capabilities(((0, 3550), (0, 900), (10, 40)), True)
TEST_CONFIG = CameraConfig("192.0.2.64", "test-user", "special:@/password")
TEST_ENV = {"CAM_IP": "192.0.2.64", "CAM_USER": "user", "CAM_PASSWORD": "password"}
WAIT = 2
FAST_MOTION = MotionConfig(idle_poll_s=0.01, manual_confirm_poll_s=0.01, tracking_confirm_poll_s=0.01,
                           confirm_timeout_s=0.3)
MOTION_ENV = {
    "CAM_PTZ_MANUAL_PAN_STEP_DEG": "3.5", "CAM_PTZ_MANUAL_TILT_STEP_DEG": "2", "CAM_PTZ_MANUAL_ZOOM_STEP": "0.3",
    "CAM_PTZ_TRACK_PAN_STEP_DEG": "15", "CAM_PTZ_TRACK_TILT_STEP_DEG": "8",
    "CAM_PTZ_IDLE_POLL_S": "0.7", "CAM_PTZ_MANUAL_CONFIRM_POLL_S": "0.3", "CAM_PTZ_TRACK_CONFIRM_POLL_S": "0.05",
    "CAM_PTZ_CONFIRM_TIMEOUT_S": "3", "CAM_PTZ_CONFIRM_SAMPLES": "3",
}
INVALID_MOTION_ENV = (
    {"CAM_PTZ_TRACK_PAN_STEP_DEG": "20.1"}, {"CAM_PTZ_TRACK_TILT_STEP_DEG": "0"},
    {"CAM_PTZ_MANUAL_PAN_STEP_DEG": "0.2"}, {"CAM_PTZ_MANUAL_TILT_STEP_DEG": "1.25"},
    {"CAM_PTZ_MANUAL_ZOOM_STEP": "NaN"}, {"CAM_PTZ_IDLE_POLL_S": "inf"},
    {"CAM_PTZ_TRACK_CONFIRM_POLL_S": "0"}, {"CAM_PTZ_MANUAL_CONFIRM_POLL_S": "0.8"},
    {"CAM_PTZ_CONFIRM_TIMEOUT_S": "0.1"}, {"CAM_PTZ_CONFIRM_TIMEOUT_S": "5"},
    {"CAM_PTZ_CONFIRM_SAMPLES": "1"}, {"CAM_PTZ_CONFIRM_SAMPLES": "2.5"},
    {"CAM_PTZ_CONFIRM_TIMEOUT_S": "1", "CAM_PTZ_CONFIRM_SAMPLES": "5", "CAM_PTZ_MANUAL_CONFIRM_POLL_S": "0.5"},
)


class FakeISAPI:
    def __init__(self, *, move=True):
        self.position = START_POSITION
        self.moves = []
        self.stops = 0
        self.status_reads = 0
        self.apply_motion = move
        self.sent = Event()

    def capabilities(self):
        return MODEL_CAPS

    def status(self):
        self.status_reads += 1
        return self.position

    def move(self, position):
        self.moves.append(position)
        if self.apply_motion:
            self.position = position
        self.sent.set()

    def stop(self):
        self.stops += 1

    def close(self):
        pass


class CameraContractTest(unittest.TestCase):
    def test_config_escapes_credentials_and_disables_incomplete_settings(self):
        self.assertIsNone(CameraConfig.from_env({}))
        self.assertIsNone(CameraConfig.from_env({**TEST_ENV, "CAM_IP": "http://wrong"}))
        self.assertEqual(CameraConfig.from_env(TEST_ENV).ip, TEST_CONFIG.ip)
        self.assertIn("special%3A%40%2Fpassword", TEST_CONFIG.rtsp_url())
        self.assertNotIn(TEST_CONFIG.password, repr(TEST_CONFIG))
        self.assertNotIn(TEST_CONFIG.user, repr(TEST_CONFIG))

    def test_capabilities_and_position_are_parsed_in_native_units(self):
        self.assertEqual(parse_capabilities(CAP_XML), MODEL_CAPS)
        self.assertEqual(parse_status(STATUS_XML), START_POSITION)
        self.assertEqual(parse_capabilities(RANGE_XML), Capabilities(((20, 3500), (0, 900), (10, 30)), False))
        for parser in (parse_status, parse_capabilities):
            with self.assertRaises(CameraError):
                parser(INVALID_XML)

    def test_steps_clamped_and_do_not_change_other_axes(self):
        cases = {"left": Position(2630, 117, 10), "right": Position(2730, 117, 10),
                 "up": Position(2680, 167, 10), "down": Position(2680, 67, 10),
                 "zoom_in": Position(2680, 117, 12), "zoom_out": START_POSITION}
        for action, expected in cases.items():
            self.assertEqual(goal_for(START_POSITION, MODEL_CAPS, action), expected)
        self.assertEqual(goal_for(Position(3545, 800, 40), MODEL_CAPS, "right"), Position(3550, 800, 40))
        self.assertEqual(goal_for(Position(2, 0, 10), MODEL_CAPS, "left"), Position(0, 0, 10))
        self.assertEqual(goal_for(START_POSITION, MODEL_CAPS, "track", (5000, -100)), Position(2780, 17, 10))
        with self.assertRaises(ValueError):
            goal_for(Position(3600, 117, 10), MODEL_CAPS, "left")

    def test_motion_settings_and_default_dynamics(self):
        defaults = MotionConfig.from_env({})
        self.assertEqual(defaults, MotionConfig((50, 50, 2), (100, 100, 0), 0.5, 0.25, 0.1, 4.0, 2))
        config = MotionConfig.from_env(MOTION_ENV)
        self.assertEqual(config, MotionConfig((35, 20, 3), (150, 80, 0), 0.7, 0.3, 0.05, 3.0, 3))
        self.assertEqual(goal_for(START_POSITION, MODEL_CAPS, "right", motion=config), Position(2715, 117, 10))
        self.assertEqual(goal_for(START_POSITION, MODEL_CAPS, "up", motion=config), Position(2680, 137, 10))
        self.assertEqual(goal_for(START_POSITION, MODEL_CAPS, "zoom_in", motion=config), Position(2680, 117, 13))
        self.assertEqual(goal_for(START_POSITION, MODEL_CAPS, "track", (5000, -100), config), Position(2830, 37, 10))
        for settings in INVALID_MOTION_ENV:
            with self.subTest(settings=settings), self.assertRaises(ValueError):
                MotionConfig.from_env(settings)

    def test_ack_requires_xml_success_not_http_success(self):
        confirm_response(RESPONSE_OK)
        with self.assertRaises(RejectedError):
            confirm_response(RESPONSE_BAD)
        with self.assertRaises(CameraError):
            confirm_response(INVALID_XML)

    def test_isapi_put_and_final_auth_failure_latch(self):
        session = MagicMock()
        # Контекстный менеджер ответа моделирует уже завершённый Digest-обмен.
        response = session.request.return_value.__enter__.return_value
        response.status_code = 200
        response.raw.read.return_value = RESPONSE_OK
        gate = AuthGate()
        api = ISAPIClient(TEST_CONFIG, gate, session)
        api.move(START_POSITION)
        root = ET.fromstring(session.request.call_args.kwargs["data"])
        fields = {item.tag.rpartition("}")[-1]: item.text for item in root[0]}
        self.assertEqual(fields, {"azimuth": "2680", "elevation": "117", "absoluteZoom": "10"})
        api.stop()
        root = ET.fromstring(session.request.call_args.kwargs["data"])
        self.assertEqual({item.tag.rpartition("}")[-1]: item.text for item in root}, {"pan": "0", "tilt": "0", "zoom": "0"})
        response.raw.read.return_value = RESPONSE_AUTH
        with self.assertRaises(AuthorizationError):
            api.status()
        self.assertTrue(gate.blocked.is_set())
        response.status_code = 200
        with self.assertRaises(AuthorizationError):
            api.status()
        self.assertEqual(session.request.call_count, 3)

    def test_rtsp_denial_detected_without_logging_url(self):
        self.assertTrue(authorization_failure(RuntimeError("Server returned 401 Unauthorized")))
        self.assertFalse(authorization_failure(TimeoutError()))

    def test_http_401_is_final_after_digest_and_prevents_reconnect(self):
        session = MagicMock()
        session.request.return_value.__enter__.return_value.status_code = 401
        gate = AuthGate()
        api = ISAPIClient(TEST_CONFIG, gate, session)
        with self.assertRaises(AuthorizationError):
            api.capabilities()
        with self.assertRaises(AuthorizationError):
            api.move(START_POSITION)
        self.assertTrue(gate.blocked.is_set())
        self.assertEqual(session.request.call_count, 1)

    def test_login_html_stops_repeated_auth_attempts(self):
        session = MagicMock()
        response = session.request.return_value.__enter__.return_value
        response.status_code, response.raw.read.return_value = 200, INVALID_XML
        gate = AuthGate()
        with self.assertRaises(AuthorizationError):
            ISAPIClient(TEST_CONFIG, gate, session).status()
        self.assertTrue(gate.blocked.is_set())


class ControllerTest(unittest.TestCase):
    def controller(self, client, motion=FAST_MOTION):
        control = PTZController(client, AuthGate(), motion)
        control.start()
        self.addCleanup(control.close)
        deadline = monotonic() + WAIT
        while monotonic() < deadline and not control.snapshot().available:
            Event().wait(0.01)
        self.assertTrue(control.snapshot().available)
        return control

    def test_no_motion_on_start_and_one_put_per_manual_step(self):
        client = FakeISAPI()
        control = self.controller(client)
        self.assertEqual(client.moves, [])
        self.assertTrue(control.manual("right").success)
        self.assertEqual(client.moves, [Position(2730, 117, 10)])
        self.assertEqual(control.manual("unknown").code, "rejected")
        self.assertEqual(len(client.moves), 1)

    def test_ack_without_movement_returns_unknown_no_retry(self):
        client = FakeISAPI(move=False)
        control = self.controller(client)
        self.assertEqual(control.manual("right").code, "unknown")
        self.assertEqual(len(client.moves), 1)

    def test_status_rejected_after_ack_does_not_report_rejected_movement(self):
        client = FakeISAPI()
        control = self.controller(client)
        original = client.status

        def status():
            if client.sent.is_set():
                raise RejectedError()
            return original()

        client.status = status
        self.assertEqual(control.manual("right").code, "unknown")
        self.assertEqual(len(client.moves), 1)

    def test_stop_preempts_waiting_target_and_is_never_motion(self):
        client = FakeISAPI(move=False)
        control = self.controller(client)
        results = []
        thread = Thread(target=lambda: results.append(control.manual("right")), daemon=True)
        thread.start()
        self.assertTrue(client.sent.wait(WAIT))
        self.assertEqual(control.manual("left").code, "busy")
        self.assertTrue(control.manual("stop").success)
        thread.join(WAIT)
        self.assertEqual(results[0].code, "cancelled")
        self.assertTrue(control.manual("stop").success)
        self.assertEqual((len(client.moves), client.stops), (1, 2))

    def test_manual_preempts_tracking_without_queuing_more_steps(self):
        client = FakeISAPI(move=False)
        control = self.controller(client)
        results = []
        lease, _ = control.arm_tracking()
        thread = Thread(target=lambda: results.append(control.track(2800, 117, lease, monotonic() + 0.5)), daemon=True)
        thread.start()
        self.assertTrue(client.sent.wait(WAIT))
        client.apply_motion = True
        self.assertTrue(control.manual("left").success)
        thread.join(WAIT)
        self.assertEqual(results[0].code, "cancelled")
        self.assertEqual(client.moves, [Position(2780, 117, 10), Position(2630, 117, 10)])

    def test_tracking_confirms_each_larger_step_and_does_not_poll_immediately(self):
        client = FakeISAPI()
        control = self.controller(client, replace(FAST_MOTION, idle_poll_s=1, confirm_samples=3))
        initial_reads = client.status_reads
        lease, _ = control.arm_tracking()
        for expected in (Position(2780, 117, 10), Position(2880, 117, 10)):
            result = control.track(2880, 117, lease, monotonic() + 0.5)
            self.assertTrue(result.success)
            self.assertEqual(result.position, expected)
        self.assertEqual(client.moves, [Position(2780, 117, 10), Position(2880, 117, 10)])
        # Один свежий GET перед PUT и три подтверждения на шаг. Нет лишнего GET между шагами.
        self.assertEqual(client.status_reads, initial_reads + 8)
        Event().wait(0.05)
        self.assertEqual(client.status_reads, initial_reads + 8)


class VideoTest(unittest.TestCase):
    def test_latest_slot_replaces_frames_and_discards_stale(self):
        latest = Latest()
        latest.put(Frame(b"old", 1, monotonic()))
        latest.put(Frame(b"new", 2, monotonic()))
        self.assertEqual(latest.take().data, b"new")
        self.assertIsNone(latest.take())
        latest.put(Frame(b"stale", 3, monotonic() - 3))
        self.assertIsNone(latest.take())

    def test_jpeg_conversion_1280x720(self):
        try:
            import av
            from PIL import Image
        except ImportError:
            self.skipTest("PyAV/Pillow доступны в образе camera")
        frame = av.VideoFrame(1920, 1080, "rgb24")
        for plane in frame.planes:
            plane.update(bytes(plane.buffer_size))
        with Image.open(BytesIO(encode_jpeg(frame))) as image:
            self.assertEqual((image.format, image.size), ("JPEG", (1280, 720)))


if __name__ == "__main__":
    unittest.main()
