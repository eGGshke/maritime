import os
import time
import unittest
import uuid
from threading import Event, Lock, Thread

from tests import (
    ACCEPTED,
    CONTROL_TOPICS,
    GAZEBO_COMMAND,
    HEARTBEAT_ERROR,
    HEARTBEAT_INTERVAL,
    HEARTBEAT_TOPICS,
    LEFT,
    MAIN_MODULE,
    OFF,
    configured_thrusts,
    PARTITION_ENV,
    PARTITION_PREFIX,
    POLL_INTERVAL,
    REJECTED,
    REQUEST_TIMEOUT_MS,
    RIGHT,
    STABLE_INTERVAL,
    STARTUP_TIMEOUT,
    STATE_TIMEOUT,
    THRUST_TOPICS,
    TIMEOUT_ERROR,
    WATCHDOG_TIMEOUT,
    WORLD_CONTROL,
    WORLD_ENV,
    WORLD_STATS,
)
from tests.battery_integration import process


class DriveIntegrationTest(unittest.TestCase):
    def test_drive(self):
        left_on, right_on = configured_thrusts()
        os.environ[PARTITION_ENV] = (
                PARTITION_PREFIX + uuid.uuid4().hex
        )

        from gz.transport13 import Node
        from gz.msgs10.boolean_pb2 import Boolean
        from gz.msgs10.double_pb2 import Double
        from gz.msgs10.empty_pb2 import Empty
        from gz.msgs10.stringmsg_pb2 import StringMsg
        from gz.msgs10.world_control_pb2 import WorldControl
        from gz.msgs10.world_stats_pb2 import WorldStatistics

        node = Node()
        mutex = Lock()

        thrust = [None, None]
        paused = None
        changed_at = time.monotonic()

        enabled = set()
        errors = []
        shutdown = Event()

        heartbeats = [
            node.advertise(topic, Empty)
            for topic in HEARTBEAT_TOPICS
        ]

        def on_thrust(i, msg):
            nonlocal changed_at

            with mutex:
                if thrust[i] != msg.data:
                    changed_at = time.monotonic()

                thrust[i] = msg.data

        def on_stats(msg):
            nonlocal paused

            with mutex:
                paused = msg.paused

        for i, topic in enumerate(THRUST_TOPICS):
            self.assertTrue(node.subscribe(
                Double,
                topic,
                lambda msg, index=i: on_thrust(index, msg),
            ))

        self.assertTrue(node.subscribe(
            WorldStatistics, WORLD_STATS, on_stats,
        ))

        def heartbeat_loop():
            try:
                while not shutdown.is_set():
                    with mutex:
                        active = tuple(enabled)

                    for i in active:
                        if not heartbeats[i].publish(Empty()):
                            raise RuntimeError(HEARTBEAT_ERROR)

                    shutdown.wait(HEARTBEAT_INTERVAL)

            except Exception as error:
                with mutex:
                    errors.append(error)

        def wait_for(predicate, timeout=STATE_TIMEOUT):
            deadline = time.monotonic() + timeout

            while time.monotonic() < deadline:
                with mutex:
                    if errors:
                        self.fail(errors[0])

                    if predicate():
                        return

                time.sleep(POLL_INTERVAL)

            self.fail((TIMEOUT_ERROR, thrust))

        def expect(expected, timeout=STATE_TIMEOUT):
            wait_for(
                lambda: tuple(thrust) == expected
                        and time.monotonic() - changed_at
                        >= STABLE_INTERVAL,
                timeout,
            )

        def control(i, start, expected=ACCEPTED):
            if not start:
                with mutex:
                    enabled.discard(i)

            ok, reply = node.request(
                CONTROL_TOPICS[i],
                Boolean(data=start),
                Boolean,
                StringMsg,
                REQUEST_TIMEOUT_MS,
            )

            self.assertTrue(ok)
            self.assertEqual(reply.data, expected)

            if start and expected == ACCEPTED:
                with mutex:
                    enabled.add(i)

        def set_paused(value):
            ok, reply = node.request(
                WORLD_CONTROL,
                WorldControl(pause=value),
                WorldControl,
                Boolean,
                REQUEST_TIMEOUT_MS,
            )

            self.assertTrue(ok)
            self.assertTrue(reply.data)

            wait_for(lambda: paused is value)

        with process(*GAZEBO_COMMAND, os.environ[WORLD_ENV]):
            wait_for(
                lambda: paused is False,
                STARTUP_TIMEOUT,
            )

            worker = Thread(
                target=heartbeat_loop,
                daemon=True,
            )
            worker.start()

            try:
                control(LEFT, False)
                control(RIGHT, False)
                expect((OFF, OFF))

                control(LEFT, True)
                expect((left_on, OFF))

                control(LEFT, True)
                expect((left_on, OFF))

                control(RIGHT, True)
                expect((left_on, right_on))

                control(LEFT, False)
                expect((OFF, right_on))

                control(RIGHT, False)
                expect((OFF, OFF))

                # Независимый watchdog
                control(LEFT, True)
                control(RIGHT, True)
                expect((left_on, right_on))

                with mutex:
                    enabled.discard(LEFT)

                expect((OFF, right_on), WATCHDOG_TIMEOUT)

                # Heartbeat не запускает двигатель заново
                with mutex:
                    enabled.add(LEFT)

                expect((OFF, right_on))

                control(LEFT, True)
                expect((left_on, right_on))

                # Пауза останавливает оба двигателя
                set_paused(True)
                expect((OFF, OFF))

                control(LEFT, True, REJECTED)

                # После паузы старые heartbeat не включают моторы
                set_paused(False)
                expect((OFF, OFF))

                control(LEFT, True)
                expect((left_on, OFF))

                control(LEFT, False)
                control(RIGHT, False)
                expect((OFF, OFF))

            finally:
                shutdown.set()
                worker.join()


if __name__ == MAIN_MODULE:
    unittest.main()
