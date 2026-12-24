"""Проверки команды pause от Foxglove до Gazebo и обратно через /sim/state."""

import subprocess
import unittest

from gz.msgs10.boolean_pb2 import Boolean
from gz.msgs10.world_control_pb2 import WorldControl
from gz.transport13 import Node, NodeOptions

from tests.foxglove_bridge import ROOT, BridgeTestCase, stop_process
from tests.test_foxglove_service import FoxgloveServiceCalls
from tests.test_foxglove_state import FoxgloveStateStream


WORLD = ROOT / "sim/worlds/sydney_regatta.sdf"
GAZEBO_CONTROL = "/world/sydney_regatta/control"


class FoxglovePauseTest(FoxgloveServiceCalls, FoxgloveStateStream, BridgeTestCase):
    def setUp(self):
        super().setUp()
        self.service_id = self.discover_service()
        self.subscribe_state()

    def pause(self):
        return self.call(self.service_id, 1, "pause")

    def start_running_world(self):
        world = subprocess.Popen(
            ["gz", "sim", "-s", "-r", "-v", "2", "--render-engine-api-backend", "metal", str(WORLD)],
            cwd=ROOT,
            env=self.bridge_env,
        )
        self.addCleanup(stop_process, world)

        running = self.state("запущенный Sydney Regatta",
                             lambda row: row["fresh"] and not row["paused"], timeout=20)
        return self.state("рост счётчика до вызова pause",
                          lambda row: row["fresh"] and not row["paused"]
                          and row["iterations"] > running["iterations"])

    def assert_confirmed_pause(self, running):
        paused = self.state("свежая подтверждённая пауза",
                            lambda row: row["fresh"] and row["paused"] and row["stable_pause"])
        self.assertGreaterEqual(paused["iterations"], running["iterations"])
        self.assertGreaterEqual(paused["sim_s"], running["sim_s"])
        still_paused = self.state("следующий свежий снимок на паузе")
        for key in ("fresh", "paused", "stable_pause"):
            self.assertIs(still_paused[key], True)
        for key in ("iterations", "sim_s"):
            self.assertEqual(still_paused[key], paused[key])

    def test_direct_gazebo_pause_reaches_state_stream(self):
        running = self.start_running_world()
        options = NodeOptions()
        options.partition = self.partition
        node = Node(options)
        ok, reply = node.request(GAZEBO_CONTROL, WorldControl(pause=True), WorldControl,
                                 Boolean, 3000)
        self.assertTrue(ok)
        self.assertTrue(reply.data)
        self.assert_confirmed_pause(running)

    def test_live_world_confirms_pause_in_state_stream(self):
        running = self.start_running_world()
        self.assertEqual(self.pause(), {"result": "accepted"})
        self.assert_confirmed_pause(running)

    def test_pause_with_stale_statistics(self):
        self.connect_stats()
        self.send(False, 381, 1, 524_000_000)
        self.sample(381, 1.524, paused=False, stable=False)
        self.state("устаревшая статистика", lambda row: row.get("age_ms", 0) >= 1000
                   and not row["fresh"])
        self.assertEqual(self.pause(), {"result": "stale"})

    def test_pause_without_control_reply_is_unknown(self):
        # Источник статистики есть, но в этой партиции нет сервиса управления.
        self.connect_stats()
        self.send(False, 381, 1, 524_000_000)
        self.sample(381, 1.524, paused=False, stable=False)
        self.assertEqual(self.pause(), {"result": "unknown"})
        row = self.state("состояние после отсутствия ответа")
        self.assertIs(row["paused"], False)
        self.assertIs(row["stable_pause"], False)


if __name__ == "__main__":
    unittest.main()
