"""Интеграционные сценарии управления двигателями через Foxglove."""

import math
import os
import subprocess
import time
import unittest

from websockets.sync.client import connect

from tests import (ACCEPTED, GAZEBO_COMMAND, LEFT, MAIN_MODULE, OFF, ON, REJECTED, RIGHT,
                   STARTUP_TIMEOUT, STATE_TIMEOUT, WATCHDOG_TIMEOUT, WORLD_CONTROL, WORLD_ENV)
from tests.foxglove_bridge import BridgeTestCase, FoxgloveTestClient, PROTOCOL, ROOT, stop_process
from tests.gazebo_probe import GazeboProbe


ENGINE_SERVICE = "/wamv/engine/control"
SIM_TOPIC = "/sim/state"
ENGINE_TOPICS = ("/wamv/engine/left/state", "/wamv/engine/right/state")
ENGINE_NAMES = ("left", "right")
START = "start"
STOP = "stop"
ENGINE = "engine"
ACTION = "action"
RESULT = "result"
INVALID = "invalid"
BUSY = "busy"
FRESH = "fresh"
PAUSED = "paused"
REQUESTED = "requested_running"
ACTUAL = "actual_running"
STATUS = "status"
THRUST = "thrust_n"
OMEGA = "omega_rad_s"
RUNNING = "running"
STOPPED = "stopped"
ZERO_SPEED_RAD_S = 0.1
NO_RESTART_INTERVAL = 1.0
CLIENT_OPEN_TIMEOUT = 2
CLIENT_CLOSE_TIMEOUT = 1
PROBE_FRESH_NS = 500_000_000
PAUSE_REQUEST_TIMEOUT = 5
PAUSE_COMMAND = ("gz", "service", "-s", WORLD_CONTROL, "--reqtype", "gz.msgs.WorldControl",
                 "--reptype", "gz.msgs.Boolean", "--timeout", "3000", "--req")
PAUSE_PAYLOADS = {True: "pause: true", False: "pause: false"}
PAUSE_REPLY = "data: true"
PAUSE_DESCRIPTION = "состояние паузы {}"
WATCHDOG_LOG = "Watchdog: сброс тяги за {:.3f} с после завершения моста"
CRASH_TIMEOUT = 3
NS_PER_SECOND = 1_000_000_000
POSE_TOPIC = "/wamv/pose"
YAW = "yaw_deg"
SIM_S = "sim_s"
TURN_DURATION_S = 3.0
TURN_TIMEOUT_S = 10.0
TURN_MIN_DEG = 0.1
FULL_CIRCLE_DEG = 360.0
HALF_CIRCLE_DEG = FULL_CIRCLE_DEG / 2
POSE_DESCRIPTION = "положение катера"
TURN_LOG = "{}: изменение курса {:+.3f}° за {:.3f} с симуляции"
RAW_TRANSITION_LOG = "{} {}: тяга {:.3f} с, вращение {:.3f} с, Foxglove {:.3f} с"
WORLD_READY = "свежая статистика работающего мира"
STATE_DESCRIPTION = "состояние двигателей {}"
STATE_ERROR = "{}; последние сообщения: {}"
TRANSITION_LOG = "{} {} -> {}: подтверждено за {:.3f} с"
HOLD_ERROR = "Состояние двигателей изменилось: {}"
HOLD_TELEMETRY_ERROR = "Во время наблюдения не обновлялась телеметрия {}"

IDLE = (False, False)
LEFT_ONLY = (True, False)
RIGHT_ONLY = (False, True)
BOTH = (True, True)
SEQUENCES = (
    ((0, True, LEFT_ONLY), (1, True, BOTH), (0, False, RIGHT_ONLY), (1, False, IDLE)),
    ((1, True, RIGHT_ONLY), (0, True, BOTH), (1, False, LEFT_ONLY), (0, False, IDLE)),
)
INVALID_PAYLOADS = (
    b'{"engine":"center","action":"start"}',
    b'{"engine":"left","action":"reverse"}',
    b'{"engine":"all","action":"start"}',
    b'{"engine":"all","action":"stop"}',
    b'{"engine":"left"}',
    b'{"action":"start"}',
    b'{"engine":1,"action":"start"}',
    b'{"engine":"left","action":true}',
    b'{"engine":"left","action":"start","extra":1}',
    b'{"engine":"left","engine":"right","action":"start"}',
    b'{"engine":',
    b'[]',
    b'null',
)


class EngineStand(BridgeTestCase):
    def setUp(self):
        super().setUp()
        server = subprocess.Popen([*GAZEBO_COMMAND, self.prepare_world()], cwd=ROOT,
                                  env=self.bridge_env, start_new_session=True)
        self.addCleanup(stop_process, server)
        self.gazebo_process = server
        self.client = FoxgloveTestClient(self.ws)
        self.client.subscribe(SIM_TOPIC, *ENGINE_TOPICS)
        self.client.wait_until(self.world_ready, WORLD_READY, STARTUP_TIMEOUT)

    def prepare_world(self):
        return os.environ[WORLD_ENV]

    def open_client(self, *topics):
        ws = self.enterContext(connect(self.url, proxy=None, subprotocols=[PROTOCOL],
                                       open_timeout=CLIENT_OPEN_TIMEOUT, close_timeout=CLIENT_CLOSE_TIMEOUT))
        self.assertEqual(ws.subprotocol, PROTOCOL)
        client = FoxgloveTestClient(ws)
        client.subscribe(*topics)
        return client

    def open_probe(self):
        probe = GazeboProbe(self.partition)
        self.addCleanup(probe.close)
        return probe

    def world_ready(self, client=None):
        client = self.client if client is None else client
        row = client.samples.get(SIM_TOPIC, {})
        return row.get(FRESH) is True and row.get(PAUSED) is False

    @staticmethod
    def matches(row, running, allow_missing_thrust=False):
        omega = row.get(OMEGA)
        thrust = row.get(THRUST)
        thrust_matches = thrust == (ON if running else OFF) or (allow_missing_thrust and not running and thrust is None)
        return (row.get(FRESH) is True
                and row.get(REQUESTED) is running
                and row.get(ACTUAL) is running
                and row.get(STATUS) == (RUNNING if running else STOPPED)
                and thrust_matches
                and isinstance(omega, (int, float)) and math.isfinite(omega)
                and (abs(omega) > ZERO_SPEED_RAD_S) is running)

    def versions(self, observer=None):
        observer = self.client if observer is None else observer
        return {topic: observer.versions.get(topic, 0) for topic in ENGINE_TOPICS}

    def expect(self, expected, before, observer=None, *, allow_missing_thrust=False):
        observer = self.client if observer is None else observer

        def confirmed():
            return self.world_ready(observer) and all(
                observer.versions.get(topic, 0) > before[topic]
                and self.matches(observer.samples.get(topic, {}), running, allow_missing_thrust)
                for topic, running in zip(ENGINE_TOPICS, expected)
            )

        try:
            observer.wait_until(confirmed, STATE_DESCRIPTION.format(expected), STATE_TIMEOUT)
        except AssertionError as error:
            self.fail(STATE_ERROR.format(error, observer.samples))

    def hold(self, expected, observer=None, *, allow_missing_thrust=False):
        observer = self.client if observer is None else observer
        topics = (SIM_TOPIC, *ENGINE_TOPICS)
        before = {topic: observer.versions.get(topic, 0) for topic in topics}
        deadline = time.monotonic() + NO_RESTART_INTERVAL
        while (remaining := deadline - time.monotonic()) > 0:
            try:
                observer.receive(remaining)
            except TimeoutError:
                break
            self.assertTrue(self.world_ready(observer), HOLD_ERROR.format(observer.samples))
            for topic, running in zip(ENGINE_TOPICS, expected):
                self.assertTrue(self.matches(observer.samples.get(topic, {}), running, allow_missing_thrust),
                                HOLD_ERROR.format(observer.samples))
        for topic in topics:
            self.assertGreater(observer.versions.get(topic, 0), before[topic], HOLD_TELEMETRY_ERROR.format(topic))

    @staticmethod
    def send_command(client, engine, running):
        action = START if running else STOP
        return client.send_call(ENGINE_SERVICE, {ENGINE: ENGINE_NAMES[engine], ACTION: action})

    def command(self, engine, running, *, client=None, result=ACCEPTED):
        client = self.client if client is None else client
        call_id = self.send_command(client, engine, running)
        self.assertEqual(client.wait_reply(call_id), {RESULT: result})

    def transition(self, engine, running, expected, probe=None):
        before = self.versions()
        started = time.monotonic_ns()
        self.command(engine, running)
        self.expect(expected, before)
        elapsed = (time.monotonic_ns() - started) / NS_PER_SECOND
        print(TRANSITION_LOG.format(ENGINE_NAMES[engine], START if running else STOP, expected, elapsed), flush=True)
        if probe is not None:
            raw = probe.wait_until(lambda snapshot: self.raw_running_matches(snapshot, expected))
            thrust_delay = (raw.thrust[engine].changed_ns - started) / NS_PER_SECOND
            rotation_delay = (raw.omega[engine].changed_ns - started) / NS_PER_SECOND
            self.assertGreaterEqual(thrust_delay, 0)
            self.assertGreaterEqual(rotation_delay, 0)
            self.assertLessEqual(thrust_delay, STATE_TIMEOUT)
            self.assertLessEqual(rotation_delay, STATE_TIMEOUT)
            print(RAW_TRANSITION_LOG.format(ENGINE_NAMES[engine], START if running else STOP,
                                            thrust_delay, rotation_delay, elapsed), flush=True)

    def reset_engines(self):
        before = self.versions()
        self.command(LEFT, False)
        self.command(RIGHT, False)
        self.expect(IDLE, before)

    @staticmethod
    def raw_thrust_matches(snapshot, expected):
        return all(sample is not None and sample.value == (ON if running else OFF)
                   for sample, running in zip(snapshot.thrust, expected))

    @classmethod
    def raw_running_matches(cls, snapshot, expected):
        now = time.monotonic_ns()
        return (cls.raw_thrust_matches(snapshot, expected)
                and snapshot.paused is not None and snapshot.paused.value is False
                and now - snapshot.paused.received_ns <= PROBE_FRESH_NS
                and all(sample is not None and now - sample.received_ns <= PROBE_FRESH_NS
                        and (abs(sample.value) > ZERO_SPEED_RAD_S) is running
                        for sample, running in zip(snapshot.omega, expected)))

    def set_paused(self, paused):
        result = subprocess.run([*PAUSE_COMMAND, PAUSE_PAYLOADS[paused]], cwd=ROOT, env=self.bridge_env,
                                check=True, capture_output=True, text=True, timeout=PAUSE_REQUEST_TIMEOUT)
        self.assertIn(PAUSE_REPLY, result.stdout)

        def confirmed():
            row = self.client.samples.get(SIM_TOPIC, {})
            return row.get(FRESH) is True and row.get(PAUSED) is paused

        self.client.wait_until(confirmed, PAUSE_DESCRIPTION.format(paused), STATE_TIMEOUT)


class EngineIntegrationTest(EngineStand):
    def test_pause_resume(self):
        probe = self.open_probe()
        self.reset_engines()
        self.transition(LEFT, True, LEFT_ONLY)
        self.transition(RIGHT, True, BOTH)
        probe.wait_until(lambda snapshot: self.raw_running_matches(snapshot, BOTH))

        self.set_paused(True)
        probe.wait_until(lambda snapshot: snapshot.paused is not None and snapshot.paused.value is True
                         and self.raw_thrust_matches(snapshot, IDLE))
        self.command(LEFT, True, result=REJECTED)
        self.command(RIGHT, True, result=REJECTED)

        before = self.versions()
        self.set_paused(False)
        self.expect(IDLE, before)
        probe.wait_until(lambda snapshot: self.raw_running_matches(snapshot, IDLE))
        self.hold(IDLE)
        self.assertTrue(self.raw_running_matches(probe.snapshot(), IDLE))

    def test_bridge_crash_watchdog(self):
        probe = self.open_probe()
        self.reset_engines()
        self.transition(LEFT, True, LEFT_ONLY)
        self.transition(RIGHT, True, BOTH)
        probe.wait_until(lambda snapshot: self.raw_running_matches(snapshot, BOTH))

        started = time.monotonic_ns()
        self.bridge_process.kill()
        self.bridge_process.wait(timeout=CRASH_TIMEOUT)
        stopped = probe.wait_until(lambda snapshot: self.raw_thrust_matches(snapshot, IDLE), WATCHDOG_TIMEOUT)
        elapsed = (max(sample.changed_ns for sample in stopped.thrust) - started) / NS_PER_SECOND
        self.assertGreaterEqual(elapsed, 0)
        self.assertLessEqual(elapsed, WATCHDOG_TIMEOUT)
        print(WATCHDOG_LOG.format(elapsed), flush=True)
        stopped = probe.wait_until(lambda snapshot: self.raw_running_matches(snapshot, IDLE))

        # Новый мост не видел уже опубликованную команду нулевой тяги.
        self.ws.close()
        self.start_bridge()
        self.ws = self.connect_bridge()
        self.client = FoxgloveTestClient(self.ws)
        self.client.subscribe(SIM_TOPIC, *ENGINE_TOPICS)
        self.client.wait_until(self.world_ready, WORLD_READY, STARTUP_TIMEOUT)
        self.expect(IDLE, self.versions(), allow_missing_thrust=True)
        self.hold(IDLE, allow_missing_thrust=True)
        after = probe.snapshot()
        self.assertTrue(self.raw_running_matches(after, IDLE))
        for before_sample, after_sample in zip((*stopped.thrust, *stopped.omega), (*after.thrust, *after.omega)):
            self.assertEqual(before_sample.changed_ns, after_sample.changed_ns)

    def test_both_sequences(self):
        probe = self.open_probe()
        probe.wait_until(lambda snapshot: snapshot.paused is not None and all(sample is not None for sample in snapshot.omega))
        self.reset_engines()
        probe.wait_until(lambda snapshot: self.raw_running_matches(snapshot, IDLE))

        for sequence in SEQUENCES:
            for engine, running, expected in sequence:
                with self.subTest(engine=ENGINE_NAMES[engine], running=running, expected=expected):
                    self.transition(engine, running, expected, probe)

    def check_turn(self, engine, expected, direction):
        self.client.subscribe(POSE_TOPIC)
        self.client.wait_until(lambda: POSE_TOPIC in self.client.samples, POSE_DESCRIPTION, STARTUP_TIMEOUT)
        self.reset_engines()
        before = self.client.samples[POSE_TOPIC]
        self.transition(engine, True, expected)
        self.client.wait_until(lambda: self.client.samples[POSE_TOPIC][SIM_S] >= before[SIM_S] + TURN_DURATION_S,
                               POSE_DESCRIPTION, TURN_TIMEOUT_S)
        after = self.client.samples[POSE_TOPIC]
        delta = (after[YAW] - before[YAW] + HALF_CIRCLE_DEG) % FULL_CIRCLE_DEG - HALF_CIRCLE_DEG
        print(TURN_LOG.format(ENGINE_NAMES[engine], delta, after[SIM_S] - before[SIM_S]), flush=True)
        self.assertGreater(direction * delta, TURN_MIN_DEG)
        self.transition(engine, False, IDLE)

    def test_left_turn(self):
        self.check_turn(LEFT, LEFT_ONLY, -1)

    def test_right_turn(self):
        self.check_turn(RIGHT, RIGHT_ONLY, 1)

    def test_repeated_and_overlapping_commands(self):
        self.reset_engines()
        self.transition(LEFT, True, LEFT_ONLY)
        self.transition(LEFT, True, LEFT_ONLY)
        self.hold(LEFT_ONLY)
        self.transition(LEFT, False, IDLE)
        self.transition(LEFT, False, IDLE)
        self.hold(IDLE)

        # Оба запроса отправляются до ожидания первого ответа.
        for running, expected in ((True, BOTH), (False, IDLE)):
            before = self.versions()
            calls = [self.send_command(self.client, engine, running) for engine in (LEFT, RIGHT)]
            for call_id in calls:
                self.assertEqual(self.client.wait_reply(call_id), {RESULT: ACCEPTED})
            self.expect(expected, before)
            self.hold(expected)

    def test_competing_clients(self):
        self.reset_engines()
        second = self.open_client(SIM_TOPIC)
        second.wait_until(lambda: self.world_ready(second), WORLD_READY)

        before = self.versions()
        first_call = self.send_command(self.client, LEFT, True)
        second_call = self.send_command(second, LEFT, True)
        replies = (self.client.wait_reply(first_call), second.wait_reply(second_call))
        self.assertCountEqual(replies, ({RESULT: ACCEPTED}, {RESULT: BUSY}))
        self.expect(LEFT_ONLY, before)
        self.hold(LEFT_ONLY)

        # Явная остановка разрешена независимо от того, кто выиграл конфликт.
        self.transition(LEFT, False, IDLE)

    def test_invalid_requests(self):
        self.reset_engines()
        self.transition(LEFT, True, LEFT_ONLY)
        for payload in INVALID_PAYLOADS:
            with self.subTest(payload=payload):
                before = self.versions()
                call_id = self.client.send_raw_call(ENGINE_SERVICE, payload)
                self.assertEqual(self.client.wait_reply(call_id), {RESULT: INVALID})
                self.expect(LEFT_ONLY, before)
                self.hold(LEFT_ONLY)
        self.transition(LEFT, False, IDLE)

    def test_client_ownership(self):
        self.reset_engines()
        owner = self.client
        second = self.open_client(*ENGINE_TOPICS)

        self.transition(LEFT, True, LEFT_ONLY)
        self.command(RIGHT, True, client=second, result=REJECTED)
        self.hold(LEFT_ONLY, owner)

        second.subscribe(SIM_TOPIC)
        second.wait_until(lambda: self.world_ready(second), WORLD_READY)
        self.expect(LEFT_ONLY, self.versions(second), second)

        before = self.versions(second)
        self.command(RIGHT, True, client=second)
        self.expect(BOTH, before, second)

        # Второй клиент сохраняет подписку и управление правым двигателем.
        before = self.versions(second)
        owner.unsubscribe(SIM_TOPIC)
        self.expect(RIGHT_ONLY, before, second)
        owner.subscribe(SIM_TOPIC)
        owner.wait_until(lambda: self.world_ready(owner), WORLD_READY)
        self.hold(RIGHT_ONLY, second)

        before = self.versions(second)
        self.command(LEFT, True, client=owner)
        self.expect(BOTH, before, second)

        before = self.versions(second)
        owner.ws.close()
        self.expect(RIGHT_ONLY, before, second)

        # Новое соединение не наследует команду предыдущего владельца.
        reconnected = self.open_client(SIM_TOPIC)
        reconnected.wait_until(lambda: self.world_ready(reconnected), WORLD_READY)
        self.hold(RIGHT_ONLY, second)

        before = self.versions(second)
        self.command(RIGHT, False, client=second)
        self.expect(IDLE, before, second)


if __name__ == MAIN_MODULE:
    unittest.main()
