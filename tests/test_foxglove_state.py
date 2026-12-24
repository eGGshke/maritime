"""Занятие 5. WorldStatistics → bridge.py → /sim/state, без сервера мира."""

import json
import struct
import time
import unittest

from gz.msgs10.world_stats_pb2 import WorldStatistics
from gz.transport13 import Node, NodeOptions

from tests.foxglove_bridge import BridgeTestCase


STATS = "/world/sydney_regatta/stats"
STATE = "/sim/state"
SUB_ID = 7
DATA = struct.Struct("<BIQ")  # Операция, номер подписки, метка времени Foxglove.


class FoxgloveStateStream:
    def subscribe_state(self):
        for event in self.announcements("объявление /sim/state до первой статистики", timeout=2):
            if not isinstance(event, dict) or event["op"] != "advertise":
                continue
            for channel in event["channels"]:
                if channel["topic"] == STATE:
                    self.assertEqual(channel["encoding"], "json")
                    self.assertEqual(channel["schemaEncoding"], "jsonschema")
                    schema = json.loads(channel["schema"])
                    self.assertEqual(schema["properties"]["sim_s"]["type"], "number")
                    self.assertEqual(schema["properties"]["fresh"]["type"], "boolean")
                    self.ws.send(json.dumps({
                        "op": "subscribe",
                        "subscriptions": [{"id": SUB_ID, "channelId": channel["id"]}],
                    }))
                    return

    def state(self, expected, matches=lambda row: True, *, timeout=3):
        last = None
        try:
            for frame in self.frames(expected, timeout=timeout):
                if not isinstance(frame, bytes) or frame[:1] != b"\x01":
                    continue
                self.assertGreaterEqual(len(frame), DATA.size)
                _, subscription, _ = DATA.unpack_from(frame)
                self.assertEqual(subscription, SUB_ID)
                last = json.loads(frame[DATA.size:])
                self.assertIsInstance(last, dict)
                if matches(last):
                    return last
        except AssertionError as error:
            error.add_note(f"Последнее сообщение {STATE} — {last}")
            raise

    def connect_stats(self):
        options = NodeOptions()
        options.partition = self.partition
        self.assertEqual(options.partition, self.partition)
        self.node = Node(options)
        self.stats = self.node.advertise(STATS, WorldStatistics)
        deadline = time.monotonic() + 6
        while not self.stats.has_connections():
            if time.monotonic() >= deadline:
                self.fail(f"Мост не подписался на {STATS}")
            time.sleep(0.05)

    def send(self, paused, iterations, sec, nsec):
        msg = WorldStatistics(paused=paused, iterations=iterations)
        msg.sim_time.sec, msg.sim_time.nsec = sec, nsec
        self.assertTrue(self.stats.publish(msg))

    def sample(self, iterations, sim_s, paused, stable):
        row = self.state(f"итерация {iterations}", lambda s: s.get("iterations") == iterations)
        self.assertIs(row["paused"], paused)
        self.assertAlmostEqual(row["sim_s"], sim_s, places=9)
        self.assertIs(row["fresh"], True)
        self.assertIs(row["stable_pause"], stable)
        self.assertGreaterEqual(row["age_ms"], 0)
        self.assertLessEqual(row["age_ms"], 1000)
        return row


class FoxgloveStateTest(FoxgloveStateStream, BridgeTestCase):
    def setUp(self):
        super().setUp()
        self.subscribe_state()

    def test_waiting_without_gazebo(self):
        for _ in range(2):
            row = self.state("периодическая публикация без Gazebo")
            self.assertEqual(row["status"], "waiting")
            self.assertIs(row["fresh"], False)

    def test_running_then_stable_pause(self):
        self.connect_stats()
        self.send(False, 381, 1, 524_000_000)
        self.sample(381, 1.524, paused=False, stable=False)
        self.send(True, 382, 1, 528_000_000)
        self.sample(382, 1.528, paused=True, stable=False)
        # Повторная публикация в Foxglove сама по себе не подтверждает паузу.
        self.sample(382, 1.528, paused=True, stable=False)
        self.send(True, 382, 1, 528_000_000)
        row = self.state("два одинаковых снимка на паузе", lambda s: s.get("stable_pause"))
        self.assertIs(row["fresh"], True)
        self.assertEqual(row["iterations"], 382)
        self.send(True, 507, 2, 28_000_000)
        self.sample(507, 2.028, paused=True, stable=False)

    def test_silence_then_recovery(self):
        self.connect_stats()
        self.send(True, 506, 2, 24_000_000)
        self.sample(506, 2.024, paused=True, stable=False)
        self.send(True, 506, 2, 24_000_000)
        self.state("подтверждение паузы", lambda s: s.get("stable_pause"))
        start = time.monotonic()
        aging = self.state("рост возраста", lambda s: s["age_ms"] >= 500)
        self.assertIs(aging["fresh"], True)
        self.assertIs(aging["stable_pause"], True)
        stale = self.state("потеря свежести за 1 с", lambda s: s["fresh"] is False)
        self.assertGreaterEqual(time.monotonic() - start, 0.7)
        self.assertGreaterEqual(stale["age_ms"], 1000)
        self.assertLess(stale["age_ms"], 1500)
        self.assertIs(stale["stable_pause"], False)
        self.assertIs(stale["paused"], True)
        self.assertEqual(stale["iterations"], 506)
        self.assertAlmostEqual(stale["sim_s"], 2.024)
        # После обрыва старый снимок не считается первым из двух.
        self.send(True, 506, 2, 24_000_000)
        resumed = self.state("возврат статистики", lambda s: s["fresh"] is True)
        self.assertIs(resumed["stable_pause"], False)
        self.assertLess(resumed["age_ms"], 500)
        self.send(False, 510, 2, 40_000_000)
        self.sample(510, 2.040, paused=False, stable=False)


if __name__ == "__main__":
    unittest.main()
