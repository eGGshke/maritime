"""P011: управляемые часы, UDP loopback и имитация единственного контроллера P005."""
from dataclasses import replace
from pathlib import Path
import socket
import struct
from threading import Event, Thread
from time import monotonic
from unittest import TestCase
from unittest.mock import patch
import tempfile

from bridge.camera.config import AuthGate
from bridge.camera.controller import PTZController
from bridge.camera.isapi import Position
from bridge.camera.tracking_ipc import TrackingEndpoint
from tests.test_camera import FAST_MOTION, FakeISAPI
from tools.head_tracking import HEAD_TRACKING, HOLD, MANUAL
from tools.head_tracking.controller import Camera, Controller
from tools.head_tracking.filter import Calibration, yaw_delta
from tools.head_tracking.ipc import IPCError
from tools.head_tracking.receiver import Config, Latest, Receiver


SOURCE = "127.0.0.1"
OTHER = "127.0.0.2"
FORMAT = "<6d"
POSITION = (1500, 450, 20)
RANGES = ((0, 3550), (0, 900), (10, 40))
CONFIG = Config(smoothing=0, max_hz=5, state_interval_s=0.1, auto_reconnect=False)
WAIT_S = 2


def packet(yaw=0, pitch=0, roll=0, x=0, y=0, z=0):
    return struct.pack(FORMAT, x, y, z, yaw, pitch, roll)


class Clock:
    def __init__(self):
        self.now = 10.0

    def __call__(self):
        return self.now

    def advance(self, seconds):
        self.now += seconds


def wait_for(predicate):
    deadline = monotonic() + WAIT_S
    while monotonic() < deadline:
        if predicate():
            return True
        Event().wait(0.005)
    return predicate()


class ReceiverTest(TestCase):
    def test_only_latest_finite_allowed_datagram_refreshes_time(self):
        clock = Clock()
        latest = Latest(SOURCE, clock)
        self.assertTrue(latest.receive(packet(179, 10, 3), SOURCE))
        old = latest.snapshot()[0]
        clock.advance(0.4)
        for data, source in ((packet()[:-1], SOURCE), (packet()+b"x", SOURCE),
                             (packet(x=float("nan")), SOURCE), (packet(roll=float("inf")), SOURCE),
                             (packet(), OTHER)):
            self.assertFalse(latest.receive(data, source))
        self.assertEqual(latest.snapshot(), (old, 1, 5))
        clock.advance(0.1)
        self.assertIsNone(latest.fresh(0.5))
        self.assertTrue(latest.receive(packet(-179, 20, 1), SOURCE))
        self.assertEqual(latest.snapshot()[0].yaw, -179)

    def test_udp_loopback_and_oversized_packets(self):
        latest = Latest(SOURCE)
        # 0 — динамический порт для теста; не меняем продакшен-конфигурацию.
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as reserved:
            reserved.bind((SOURCE, 0))
            port = reserved.getsockname()[1]
        receiver = Receiver(Config(host=SOURCE, port=port), latest)
        receiver.start()
        self.addCleanup(receiver.close)
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sender:
            sender.sendto(packet(25, 4, 7), (SOURCE, port))
            sender.sendto(packet()+b"oversized", (SOURCE, port))
        self.assertTrue(wait_for(lambda: latest.snapshot()[1:] == (1, 1)))
        self.assertEqual(latest.snapshot()[0].yaw, 25)

    def test_config_strict_limits_and_invertible_axes(self):
        for env in ({"HEAD_TRACKING_SOURCE_IP": "0.0.0.0"}, {"HEAD_TRACKING_MAX_HZ": "11"},
                    {"HEAD_TRACKING_TIMEOUT_MS": "501"}, {"HEAD_TRACKING_YAW_GAIN": "nan"},
                    {"HEAD_TRACKING_MIN_DELTA_DEG": "0.1"}, {"HEAD_TRACKING_MIN_DELTA_DEG": "nan"},
                    {"HEAD_TRACKING_DEAD_ZONE_BLEND_DEG": "-1"}, {"HEAD_TRACKING_DEAD_ZONE_BLEND_DEG": "inf"},
                    {"HEAD_TRACKING_PITCH_AXIS": "yaw"}, {"HEAD_TRACKING_PITCH_DEAD_ZONE_DEG": "-1"},
                    {"HEAD_TRACKING_AUTO_RECONNECT": "yes"}, {"HEAD_TRACKING_STATE_INTERVAL_S": "0.2"}):
            with self.assertRaises(ValueError):
                Config.from_env(env)
        self.assertEqual(Config.from_env({"HEAD_TRACKING_YAW_GAIN": "-2"}).yaw_gain, -2)
        config = Config.from_env({"HEAD_TRACKING_MIN_DELTA_DEG": "0.5", "HEAD_TRACKING_DEAD_ZONE_BLEND_DEG": "3"})
        self.assertEqual((config.min_delta, config.dead_zone_blend), (5, 3))


class FilterTest(TestCase):
    def setUp(self):
        self.clock = Clock()
        self.latest = Latest(SOURCE, self.clock)

    def head(self, *args):
        self.latest.receive(packet(*args), SOURCE)
        return self.latest.snapshot()[0]

    def test_calibration_gains_dead_zone_wrap_and_return(self):
        calibration = Calibration(CONFIG, self.head(0, 0), POSITION, RANGES, self.clock)
        self.assertEqual(calibration.target(self.head(2, -2, 90)), (1500, 450))
        self.assertEqual(calibration.target(self.head(10, 10)), (1700, 550))
        self.assertEqual(calibration.target(self.head(0, 0)), (1500, 450))
        calibration = Calibration(CONFIG, self.head(179, 0), POSITION, RANGES, self.clock)
        self.assertEqual(yaw_delta(-179, 179), 2)
        self.assertEqual(calibration.target(self.head(-179, 0)), (1500, 450))
        calibration = Calibration(CONFIG, self.head(0, 0), (3540, 890, 10), RANGES, self.clock)
        self.assertEqual(calibration.target(self.head(170, 90)), (3550, 900))

    def test_ema_smooths_and_signs_are_configurable(self):
        config = replace(CONFIG, smoothing=0.1, yaw_gain=-2)
        calibration = Calibration(config, self.head(0, 0), POSITION, RANGES, self.clock)
        self.clock.advance(0.1)
        self.assertEqual(calibration.target(self.head(10, 10)), (1374, 513))

    def test_soft_dead_zone_and_legacy_threshold(self):
        calibration = Calibration(CONFIG, self.head(), POSITION, RANGES, self.clock)
        self.assertEqual(calibration.target(self.head(2, -2)), (1500, 450))
        self.assertEqual(calibration.target(self.head(2.1, -2.1)), (1500, 450))
        self.assertEqual(calibration.target(self.head(3, -3)), (1530, 435))
        self.assertEqual(calibration.target(self.head(4, -4)), (1580, 410))
        config = replace(CONFIG, dead_zone_blend=0)
        calibration = Calibration(config, self.head(), POSITION, RANGES, self.clock)
        self.assertEqual(calibration.target(self.head(3, -3)), (1560, 420))

    def test_tilt_from_selected_axis_in_both_directions(self):
        config = Config.from_env({"HEAD_TRACKING_SMOOTHING_S": "0", "HEAD_TRACKING_PITCH_AXIS": "roll",
                                  "HEAD_TRACKING_PITCH_DEAD_ZONE_DEG": "0.5", "HEAD_TRACKING_PITCH_GAIN": "-2"})
        calibration = Calibration(config, self.head(), POSITION, RANGES, self.clock)
        self.assertEqual(calibration.target(self.head(0, 30, 0)), (1500, 450))
        self.assertEqual(calibration.target(self.head(0, 0, 10)), (1500, 250))
        self.assertEqual(calibration.target(self.head(0, 0, -10)), (1500, 650))
        config = replace(CONFIG, pitch_dead_zone=0)
        calibration = Calibration(config, self.head(), POSITION, RANGES, self.clock)
        self.assertEqual(calibration.target(self.head(0, 1)), (1500, 460))
        self.assertEqual(calibration.target(self.head(0, -1)), (1500, 440))


class FakeCamera:
    def __init__(self):
        self.position = POSITION
        self.lease = None
        self.generation = 0
        self.commands = []
        self.reason = None
        self.available = True
        self.delay = Event()
        self.delay.set()
        self.retcode = "confirmed"
        self.motion_mode = "absolute"
        self.heartbeats = []
        self.tracking_error = None
        self.recoverable = True
        self.manual_epoch = None

    def arm(self, recover=False, manual_epoch=None):
        self.generation += 1
        allowed = not recover or self.recoverable and self.manual_epoch == manual_epoch
        self.lease = str(self.generation) if self.available and allowed else None
        if self.lease is not None:
            self.reason = self.tracking_error = None
        return {"lease": self.lease, "available": self.available, "busy": False,
                "position": self.position, "ranges": RANGES, "motion_mode": self.motion_mode,
                "control_hz": 5, "pulse_ms": 450, "recoverable": self.recoverable, "manual_epoch": self.manual_epoch}

    def state(self, lease, deadline=None, target=None):
        if deadline is not None:
            self.heartbeats.append(deadline)
        return {"active": lease is not None and lease == self.lease, "available": self.available, "busy": False,
                "position": self.position, "reason": self.reason, "tracking_error": self.tracking_error,
                "recoverable": self.recoverable, "manual_epoch": self.manual_epoch}

    def release(self, lease):
        if self.lease == lease:
            self.lease = None

    def track(self, lease, target, deadline):
        self.commands.append((lease, target, deadline))
        self.delay.wait(WAIT_S)
        if lease != self.lease:
            return {"code": "cancelled"}
        self.position = (*target, self.position[2])
        return {"code": self.retcode, "position": self.position}


class HeadControllerTest(TestCase):
    def setUp(self):
        self.clock = Clock()
        self.latest = Latest(SOURCE, self.clock)
        self.camera = FakeCamera()
        self.control = Controller(CONFIG, self.latest, self.camera, self.clock)
        self.addCleanup(self.control.close)
        self.addCleanup(self.camera.delay.set)

    def head(self, yaw=0, pitch=0, roll=0):
        self.latest.receive(packet(yaw, pitch, roll), SOURCE)

    def send(self, yaw, pitch=0):
        self.head(yaw, pitch)
        self.control.tick()
        self.assertTrue(wait_for(lambda: self.control.flight is not None and self.control.flight.done()))
        self.control.tick()

    def test_manual_enable_neutral_recenter_and_preserve_zoom(self):
        self.head(10, 10)
        self.control.tick()
        self.assertEqual(self.control.mode, MANUAL)
        self.assertEqual(self.camera.commands, [])
        self.camera.position = (2680, 117, 10)
        self.assertTrue(self.control.command("enable")["ok"])
        self.control.tick()
        self.assertEqual(self.camera.commands, [])
        self.assertEqual(self.control.calibration.position, (2680, 117, 10))
        self.camera.position = (1500, 450, 20)
        self.assertTrue(self.control.command("recenter")["ok"])
        self.assertEqual(self.control.calibration.position, (1500, 450, 20))
        self.control.tick()
        self.assertEqual(self.camera.commands, [])
        self.send(20, 20)
        self.assertEqual(self.camera.position, (1700, 550, 20))
        self.control.command("manual")
        self.assertTrue(self.control.command("recenter")["ok"])
        self.assertEqual(self.control.mode, MANUAL)
        self.assertEqual(self.control.calibration.position, (1700, 550, 20))

    def test_no_motion_for_roll_dead_zone_or_missing_data(self):
        self.assertFalse(self.control.command("enable")["ok"])
        self.head()
        self.assertTrue(self.control.command("enable")["ok"])
        self.head(2, -2, 180)
        self.control.tick()
        self.assertEqual(self.camera.commands, [])
        self.camera.available = False
        self.clock.advance(0.2)
        self.control.tick()
        self.assertEqual(self.control.mode, HOLD)

    def test_configured_minimum_delta_suppresses_small_commands(self):
        self.control.config = replace(CONFIG, min_delta_deg=1, dead_zone=0)
        self.head()
        self.assertTrue(self.control.command("enable")["ok"])
        self.head(0.5)
        self.control.tick()
        self.assertEqual(self.camera.commands, [])
        self.send(0.6)
        self.assertEqual(self.camera.position, (1512, 450, 20))

    def test_rate_limit_and_latest_target_after_delayed_response(self):
        self.head()
        self.control.command("enable")
        self.camera.delay.clear()
        self.head(10)
        self.control.tick()
        self.assertTrue(wait_for(lambda: len(self.camera.commands) == 1))
        for index in range(1, 5):
            self.clock.advance(0.05)
            self.head(index * 10)
            self.control.tick()
        self.assertEqual(len(self.camera.commands), 1)
        self.camera.delay.set()
        self.assertTrue(wait_for(lambda: self.control.flight.done()))
        self.clock.advance(0.001)
        self.control.tick()
        self.assertTrue(wait_for(lambda: len(self.camera.commands) == 2))
        self.assertEqual(self.camera.commands[-1][1], (2300, 450))
        self.assertTrue(wait_for(lambda: self.control.flight.done()))
        self.control.tick()
        self.clock.advance(0.1)
        self.head(50)
        self.control.tick()
        self.assertEqual(len(self.camera.commands), 2)

    def test_watchdog_while_in_flight_does_not_resume(self):
        self.head()
        self.control.command("enable")
        self.camera.delay.clear()
        self.head(20)
        self.control.tick()
        self.assertTrue(wait_for(lambda: len(self.camera.commands) == 1))
        self.clock.advance(0.5)
        self.control.tick()
        self.assertEqual(self.control.mode, HOLD)
        self.assertIsNone(self.camera.lease)
        self.head(30)
        self.camera.delay.set()
        self.assertTrue(wait_for(lambda: self.control.flight.done()))
        self.control.tick()
        self.assertEqual(len(self.camera.commands), 1)
        self.assertEqual(self.control.mode, HOLD)

    def test_continuous_keeps_updating_target_even_at_neutral(self):
        self.camera.motion_mode, self.camera.retcode = "continuous", "accepted"
        self.head()
        self.assertTrue(self.control.command("enable")["ok"])
        self.send(0, 10)
        self.assertEqual(self.control.mode, HEAD_TRACKING)
        self.assertEqual(self.camera.position, (1500, 550, 20))
        self.clock.advance(0.21)
        self.send(0, 0)
        self.assertEqual(self.camera.position, POSITION)
        self.clock.advance(0.21)
        self.send(0, 0)
        self.assertEqual(len(self.camera.commands), 3)
        status = self.control.status()
        self.assertEqual((status["motion_mode"], status["pitch_axis"], status["neutral_position"], status["ranges"]),
                         ("continuous", "pitch", POSITION, RANGES))

    def test_continuous_rejects_rate_slower_than_pulse(self):
        self.camera.motion_mode = "continuous"
        self.control.config = replace(CONFIG, max_hz=2)
        self.head()
        self.assertFalse(self.control.command("enable")["ok"])
        self.assertEqual(self.control.mode, HOLD)
        self.assertIsNone(self.camera.lease)
        self.assertEqual(self.camera.commands, [])

    def test_continuous_renews_lease_during_slow_request_only_with_fresh_udp(self):
        self.camera.motion_mode, self.camera.retcode = "continuous", "accepted"
        self.head()
        self.control.command("enable")
        self.camera.delay.clear()
        self.head(10)
        self.control.tick()
        self.assertTrue(wait_for(lambda: len(self.camera.commands) == 1))
        for _ in range(6):
            self.clock.advance(0.11)
            self.head(10)
            self.control.tick()
        self.assertEqual(len(self.camera.commands), 1)
        self.assertEqual(len(self.camera.heartbeats), 6)
        self.assertAlmostEqual(self.camera.heartbeats[-1], self.clock() + CONFIG.timeout)
        self.assertEqual(self.control.mode, HEAD_TRACKING)
        self.clock.advance(0.51)
        self.control.tick()
        self.assertEqual(self.control.mode, HOLD)
        self.assertEqual(len(self.camera.heartbeats), 6)

    def test_continuous_hold_preserves_ptz_failure_reason_and_last_position(self):
        self.camera.motion_mode = "continuous"
        self.head()
        self.control.command("enable")
        self.camera.lease = None
        self.camera.tracking_error = "PTZ pan fault"
        self.clock.advance(0.11)
        self.control.tick()
        status = self.control.status()
        self.assertEqual(status["mode"], HOLD)
        self.assertEqual(status["reason"], "PTZ pan fault")
        self.assertEqual(status["motion_mode"], "continuous")
        self.assertEqual(status["last_position"], POSITION)
        self.assertIsNone(status["target"])

    def test_manual_stop_failure_and_no_automatic_resume(self):
        for reason, expected in (("manual", MANUAL), ("stop", HOLD), ("failed", HOLD)):
            self.head()
            self.control.command("enable")
            self.camera.lease, self.camera.reason = None, reason
            self.clock.advance(0.11)
            self.control.tick()
            self.assertEqual(self.control.mode, expected)
            self.clock.advance(0.21)
            self.head(30)
            self.control.tick()
        self.assertEqual(self.camera.commands, [])
        self.head()
        self.control.command("enable")
        self.camera.retcode = "unknown"
        self.send(10)
        self.assertEqual(self.control.mode, HOLD)
        self.assertEqual(len(self.camera.commands), 1)

    def test_unreachable_camera_enters_hold(self):
        self.head()
        self.control.command("enable")
        with patch.object(self.camera, "state", side_effect=IPCError):
            self.clock.advance(0.11)
            self.control.tick()
        self.assertEqual(self.control.mode, HOLD)

    def test_auto_reconnect_recalibrates_after_udp_loss_without_old_target(self):
        self.control.config = replace(CONFIG, auto_reconnect=True)
        self.camera.motion_mode, self.camera.retcode = "continuous", "accepted"
        self.head()
        self.control.command("enable")
        self.send(10)
        self.clock.advance(0.51)
        self.control.tick()
        self.assertTrue(self.control.status()["recovering"])
        self.assertEqual(self.control.mode, HOLD)
        self.camera.position = (1800, 300, 20)
        self.clock.advance(0.51)
        self.head(40, 10)
        self.control.tick()
        self.assertEqual(self.control.mode, HEAD_TRACKING)
        self.assertEqual(self.control.status()["neutral_position"], (1800, 300, 20))
        self.assertEqual(self.control.target, (1800, 300))
        self.assertEqual(len(self.camera.commands), 1)
        self.send(50, 20)
        self.assertEqual(self.camera.position, (2000, 400, 20))

    def test_auto_reconnect_after_ipc_failure_and_stop_during_outage(self):
        self.control.config = replace(CONFIG, auto_reconnect=True)
        self.camera.motion_mode = "continuous"
        self.head()
        self.control.command("enable")
        with patch.object(self.camera, "state", side_effect=IPCError):
            self.clock.advance(0.11)
            self.head(10)
            self.control.tick()
        self.assertTrue(self.control.status()["recovering"])
        self.clock.advance(0.51)
        self.head(15)
        self.control.tick()
        self.assertEqual(self.control.mode, HEAD_TRACKING)
        self.clock.advance(0.51)
        self.control.tick()
        self.assertTrue(self.control.status()["recovering"])
        self.camera.reason, self.camera.manual_epoch = "stop", "new-manual-epoch"
        self.clock.advance(0.51)
        self.head(30)
        self.control.tick()
        self.assertEqual(self.control.mode, HOLD)
        self.assertFalse(self.control.status()["recovering"])
        self.assertEqual(self.camera.commands, [])

    def test_explicit_hold_cancels_pending_auto_reconnect(self):
        self.control.config = replace(CONFIG, auto_reconnect=True)
        self.camera.motion_mode = "continuous"
        self.head()
        self.control.command("enable")
        self.clock.advance(0.51)
        self.control.tick()
        self.assertTrue(self.control.status()["recovering"])
        self.control.command("hold")
        self.clock.advance(1)
        self.head(20)
        self.control.tick()
        self.assertEqual(self.control.mode, HOLD)
        self.assertFalse(self.control.status()["recovering"])
        self.assertEqual(self.camera.commands, [])


class SharedPTZTest(TestCase):
    def setUp(self):
        self.fake = FakeISAPI()
        self.gate = AuthGate()
        self.ptz = PTZController(self.fake, self.gate, replace(FAST_MOTION, confirm_timeout_s=0.15))
        self.ptz.start()
        self.addCleanup(self.ptz.close)
        self.assertTrue(wait_for(lambda: self.ptz.snapshot().available))

    def test_lease_fence_step_zoom_and_spontaneous_drift(self):
        self.fake.position = Position(2680, 117, 20)
        self.assertTrue(wait_for(lambda: self.ptz.snapshot().position == self.fake.position))
        lease, state = self.ptz.arm_tracking()
        self.assertEqual(state.position, self.fake.position)
        self.assertEqual(self.ptz.track(5000, -100, lease, monotonic()-1).code, "stale")
        self.assertFalse(self.fake.moves)
        result = self.ptz.track(5000, -100, lease, monotonic()+0.5)
        self.assertEqual(result.position, Position(2780, 17, 20))
        self.fake.position = Position(2630, 17, 20)
        self.assertTrue(wait_for(lambda: not self.ptz.tracking_state(lease)[1]))
        self.assertEqual(self.ptz.track(5000, 0, lease, monotonic()+0.5).code, "cancelled")
        self.assertEqual(len(self.fake.moves), 1)

    def test_timeout_unconfirmed_is_not_retried_and_new_lease_required(self):
        self.fake.apply_motion = False
        self.fake.position = Position(2630, 117, 10)
        self.assertTrue(wait_for(lambda: self.ptz.snapshot().position == self.fake.position))
        lease, _ = self.ptz.arm_tracking()
        self.assertEqual(self.ptz.track(2680, 117, lease, monotonic()+0.5).code, "unknown")
        self.assertEqual(self.ptz.track(2680, 117, lease, monotonic()+0.5).code, "cancelled")
        self.assertEqual(len(self.fake.moves), 1)
        self.fake.apply_motion = True
        new, _ = self.ptz.arm_tracking()
        self.ptz.disarm_tracking(lease)
        self.assertTrue(self.ptz.track(2680, 117, new, monotonic()+0.5).success)

    def test_stop_and_auth_fence(self):
        lease, _ = self.ptz.arm_tracking()
        self.assertTrue(self.ptz.manual("stop").success)
        self.assertEqual(self.ptz.tracking_state(lease)[2], "stop")
        self.assertEqual(self.ptz.track(2800, 117, lease, monotonic()+0.5).code, "cancelled")
        lease, _ = self.ptz.arm_tracking()
        self.gate.blocked.set()
        self.assertFalse(self.ptz.tracking_state(lease)[1])
        self.assertIsNone(self.ptz.arm_tracking()[0])
        self.assertEqual(self.fake.moves, [])

    def test_ipc_contract_without_socket(self):
        endpoint = TrackingEndpoint.__new__(TrackingEndpoint)
        endpoint.controller = self.ptz
        state = endpoint.handle({"action": "arm"})
        lease = state["lease"]
        self.assertEqual(state["position"], (2680, 117, 10))
        result = endpoint.handle({"action": "track", "lease": lease, "target": [2800, 117], "deadline": monotonic()+0.5})
        self.assertEqual(result, {"code": "confirmed", "position": (2780, 117, 10)})
        self.assertTrue(self.ptz.manual("left").success)
        self.assertFalse(endpoint.handle({"action": "status", "lease": lease})["active"])
        self.assertEqual(endpoint.handle({"action": "status", "lease": lease})["reason"], "manual")
        self.assertEqual(endpoint.handle({"action": "track", "lease": lease, "target": [2800, 117],
                                          "deadline": monotonic()+0.5})["code"], "cancelled")
        self.assertEqual(self.fake.moves, [Position(2780, 117, 10), Position(2730, 117, 10)])

    def test_expired_target_during_status_read_does_not_move(self):
        entered, release = Event(), Event()
        original = self.fake.status
        lease, _ = self.ptz.arm_tracking()

        def status():
            entered.set()
            release.wait(WAIT_S)
            return original()

        self.fake.status = status
        result = []
        worker = Thread(target=lambda: result.append(self.ptz.track(2800, 117, lease, monotonic()+0.05)), daemon=True)
        worker.start()
        self.assertTrue(entered.wait(WAIT_S))
        Event().wait(0.06)
        release.set()
        worker.join(WAIT_S)
        self.assertEqual(result[0].code, "stale")
        self.assertEqual(self.fake.moves, [])
        self.assertTrue(self.ptz.tracking_state(lease)[1])

    def test_local_ipc_uses_same_controller_and_manual_priority(self):
        # Короткий относительный путь нужен для ограничения AF_UNIX на macOS.
        with tempfile.TemporaryDirectory(dir="tests") as directory:
            path = str(Path(directory) / "control.sock")
            try:
                endpoint = TrackingEndpoint(self.ptz, path)
            except PermissionError:
                self.skipTest("Среда запрещает создание Unix-сокета")
            try:
                camera = Camera(path)
                state = camera.arm()
                lease = state["lease"]
                self.assertEqual(state["position"], [2680, 117, 10])
                self.assertEqual(camera.track(lease, (2800, 117), monotonic()+0.5)["code"], "confirmed")
                self.assertTrue(self.ptz.manual("left").success)
                self.assertFalse(camera.state(lease)["active"])
                self.assertEqual(camera.state(lease)["reason"], "manual")
                self.assertEqual(camera.track(lease, (2800, 117), monotonic()+0.5)["code"], "cancelled")
                self.assertEqual(self.fake.moves, [Position(2780, 117, 10), Position(2730, 117, 10)])
            finally:
                endpoint.close()
