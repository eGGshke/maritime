"""Проверки запуска и изолированной остановки без Gazebo и Docker."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, call, patch

from bridge import P008_TELEMETRY_ENV, PORT_ENV
from bridge.network import TELEMETRY_PORT_ENV
from bridge.recording import RECORD_DIR_ENV, VARIANT_ENV
from tests import PARTITION_ENV, WORLD_ENV
from tests.p008_manual import BRIDGE, GUI, SERVER, RUN_PREFIX, main

MODULE = "tests.p008_manual"
VARIANT = "pnp_false"
PORT = "18766"
WORLD = "world.sdf"
RECORDINGS = "recordings"
SPAWN_ERROR = "GUI unavailable"


class P008ManualTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name)
        for name, value in (("GENERATED", self.directory), ("make_world", self.make_world),
                            ("signal.signal", Mock()), ("subprocess.run", Mock()),
                            ("wait_for_bridge", Mock())):
            self.enterContext(patch(f"{MODULE}.{name}", value))
        self.launch = self.enterContext(patch(f"{MODULE}.subprocess.Popen"))
        self.stop = self.enterContext(patch(f"{MODULE}.stop_process"))
        self.enterContext(patch.dict(os.environ, {PORT_ENV: PORT}))
        self.enterContext(patch("builtins.print"))
        self.server, self.bridge, self.gui = (Mock(returncode=0) for _ in range(3))
        self.gui.poll.return_value = 0

    @staticmethod
    def make_world(directory, model):
        return directory / WORLD

    def test_isolated_launch_and_cleanup(self):
        self.launch.side_effect = (self.server, self.bridge, self.gui)
        self.assertEqual(main(VARIANT), 0)
        self.assertEqual(self.launch.call_count, 3)
        directory, = self.directory.iterdir()
        self.assertTrue(directory.name.startswith(RUN_PREFIX))
        for args in self.launch.call_args_list:
            env = args.kwargs["env"]
            self.assertTrue(args.kwargs["start_new_session"])
            self.assertEqual(env[PARTITION_ENV], directory.name)
            self.assertEqual(env[WORLD_ENV], str(directory / WORLD))
            self.assertEqual(env[RECORD_DIR_ENV], str(directory / RECORDINGS))
            self.assertEqual(env[VARIANT_ENV], VARIANT)
            self.assertEqual(env[P008_TELEMETRY_ENV], "1")
            self.assertEqual(env[TELEMETRY_PORT_ENV], "0")
        self.assertEqual({name.name for name in directory.iterdir()}, {SERVER, BRIDGE, GUI})
        self.assertEqual(self.stop.call_args_list, [call(self.gui), call(self.bridge), call(self.server)])

    def test_failed_gui_launch_stops_server_and_bridge(self):
        self.launch.side_effect = (self.server, self.bridge, OSError(SPAWN_ERROR))
        with self.assertRaises(OSError):
            main(VARIANT)
        self.assertEqual(self.stop.call_args_list, [call(self.bridge), call(self.server)])
