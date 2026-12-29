"""Проверки архива прогона, часов команд и подписки Jetson."""

import json
import struct
import unittest
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock, patch
from zipfile import ZipFile

from bridge.engine.control_service import handle_control_request
from bridge.recording.session import metadata
from tests.p008_manual import start_network, wait_for_bridge
from tests.test_episode_validation import fixture
from tools.p008.archive import pack
from tools.p008.listen import events, listen

TESTS = Path(__file__).parent
RUN = "p008_manual_abc"
RECORDINGS = "recordings"
MCAP = "test.mcap"
EVENTS = "p008_manual_abc/recordings/test.jsonl"
ORIGINAL = "p008_manual_abc/recordings/test.mcap"
REPORT = "episodes.json"
BRIDGE = "bridge.log"
TEXT = "мост запущен"
NETWORK = {"P008_LAN_HOST": "127.0.0.1", "P008_LOG_PORT": "15760", "P008_TELEMETRY_PORT": "15761"}
ADDRESS = "ws://127.0.0.1:15761"
MODULE = "tests.p008_manual"
CLIENT = "tools.p008.listen"
INFO = '{"op":"serverInfo","capabilities":[]}'
CONTROL = '{"op":"serverInfo","capabilities":["services"]}'
ADVERTISE = '{"op":"advertise","channels":[{"topic":"/sim/recording/events","id":13}]}'
SUBSCRIPTION = {"op": "subscribe", "subscriptions": [{"id": 1, "channelId": 13}]}
SAMPLE = {"session_id": "test", "seq": 7, "topic": "/p008/radar/scan", "payload": {"target_count": 1}}
FRAME = struct.pack("<BIQ", 1, 1, 555) + json.dumps(SAMPLE).encode()
STATE_CHANNEL = '{"op":"advertise","channels":[{"topic":"/sim/recording/state","id":9}]}'
STATE_HEADER = struct.pack("<BIQ", 1, 1, 123)
RECORDING_OK = STATE_HEADER + b'{"enabled":true,"dropped":0}'
RECORDING_ERROR = STATE_HEADER + b'{"enabled":true,"dropped":1}'
REQUEST = SimpleNamespace(client_id=11, encoding="json", payload=b'{"engine":"left","action":"start"}')
FRESH = {"fresh": True, "sim_s": 1.25, "age_ms": 8}
STALE = {"fresh": False, "sim_s": 1.25, "age_ms": 1200}
RECORD = "bridge.engine.control_service.record_event"
WORLD = '<sdf><world><physics><max_step_size>0.004</max_step_size></physics><model name="wamv"><pose>0 0 0 0 0 1</pose></model></world></sdf>'


class P008DeliveryTest(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory(dir=TESTS)
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name) / "p008-example"
        self.run_dir = self.folder / RUN
        self.recording = self.run_dir / RECORDINGS / MCAP
        self.recording.parent.mkdir(parents=True)
        (self.run_dir / BRIDGE).write_text(TEXT)

    def test_archive_includes_original_and_journal(self):
        fixture(self.recording)
        path, complete = pack(self.folder)
        self.assertTrue(complete)
        with ZipFile(path) as archive:
            self.assertIsNone(archive.testzip())
            self.assertEqual(archive.read(ORIGINAL), self.recording.read_bytes())
            self.assertEqual(archive.read(RUN + "/" + BRIDGE).decode(), TEXT)
            self.assertEqual([json.loads(line)["seq"] for line in archive.read(EVENTS).splitlines()], [1, 2, 3, 4])
            report = json.loads(archive.read(REPORT))["files"][0]["episodes"][0]
            self.assertTrue(report["analysis_ready"])
            self.assertFalse(report["action_ready"])
        with self.assertRaises(FileExistsError):
            pack(self.folder)

    def test_corrupt_mcap_preserved_for_diagnostics(self):
        fixture(self.recording, broken=True)
        path, complete = pack(self.folder)
        self.assertFalse(complete)
        with ZipFile(path) as archive:
            self.assertEqual(archive.read(ORIGINAL), self.recording.read_bytes())
            self.assertNotIn(EVENTS, archive.namelist())
            self.assertIn("invalid_or_truncated_mcap", json.loads(archive.read(REPORT))["files"][0]["reasons"])

    def test_no_recording_is_reported(self):
        path, complete = pack(self.folder)
        self.assertFalse(complete)
        with ZipFile(path) as archive:
            self.assertIn("no_mcap", json.loads(archive.read(REPORT))["files"][0]["reasons"])

    def test_only_this_run_served_and_closed(self):
        env = NETWORK.copy()
        with patch(MODULE + ".LogServer") as server, patch(MODULE + ".Thread") as thread:
            with ExitStack() as stack:
                self.assertEqual(start_network(stack, env, self.run_dir, 18766), ADDRESS)
                server.assert_called_once_with(("127.0.0.1", 15760), self.run_dir)
                self.assertEqual(env["MARITIME_TELEMETRY_PORT"], "15761")
                self.assertEqual(env["MARITIME_TELEMETRY_HOST"], "127.0.0.1")
                thread.return_value.start.assert_called_once()
            server.return_value.__enter__.return_value.shutdown.assert_called_once()
            thread.return_value.join.assert_called_once()

    def test_no_accidental_exposure_or_port_overlap(self):
        with ExitStack() as stack:
            self.assertIsNone(start_network(stack, {"MARITIME_TELEMETRY_PORT": "5761"}, self.run_dir, 18766))
            with self.assertRaises(ValueError):
                start_network(stack, NETWORK.copy(), self.run_dir, 15761)

    def test_observer_startup_requires_a_healthy_recording(self):
        with patch(MODULE + ".connect") as connect:
            ws = connect.return_value.__enter__.return_value
            ws.recv.side_effect = [INFO, STATE_CHANNEL, RECORDING_OK, INFO, STATE_CHANNEL, RECORDING_ERROR]
            wait_for_bridge({}, self.run_dir, 18766, ADDRESS)
            self.assertEqual(connect.call_args.args[0], ADDRESS)
            with self.assertRaises(RuntimeError):
                wait_for_bridge({}, self.run_dir, 18766, ADDRESS)

    def test_subscription_and_no_control(self):
        ws = Mock()
        ws.recv.side_effect = [INFO, ADVERTISE, FRAME]
        self.assertEqual(next(events(ws)), SAMPLE)
        self.assertEqual(json.loads(ws.send.call_args.args[0]), SUBSCRIPTION)
        ws.reset_mock()
        ws.recv.side_effect = [CONTROL]
        with self.assertRaises(ValueError):
            next(events(ws))
        ws.send.assert_not_called()

    def test_reconnect_reports_missing_events(self):
        with patch(CLIENT + ".connect") as connect, patch(CLIENT + ".time.sleep"), patch("builtins.print") as output:
            ws = connect.return_value.__enter__.return_value
            ws.recv.side_effect = [TimeoutError(), INFO, ADVERTISE, FRAME, KeyboardInterrupt()]
            with self.assertRaises(KeyboardInterrupt):
                listen(ADDRESS)
            self.assertEqual(connect.call_count, 2)
            self.assertIn("seq=7", output.call_args_list[-2].args[0])
            self.assertEqual(json.loads(output.call_args.args[0]), SAMPLE)

    def test_fresh_request_and_stale_reply_do_not_share_world_times(self):
        with patch(RECORD) as record:
            handle_control_request(REQUEST, on_command=Mock(return_value="accepted"), world_snapshot=Mock(side_effect=[FRESH, STALE]))
        request, response = (call.args[1] for call in record.call_args_list)
        self.assertEqual(request["command_id"], response["command_id"])
        self.assertEqual(request["sim_s"], 1.25)
        self.assertEqual(request["age_ms"], 8)
        self.assertEqual(request["sim_time_source"], "latest_world_stats")
        self.assertNotIn("sim_s", response)

    def test_no_git_preserves_model_and_world_metadata(self):
        world = self.run_dir / "world.sdf"
        world.write_text(WORLD)
        with patch.dict("os.environ", {"WORLD": str(world), "MARITIME_CODE_REVISION": ""}):
            with patch("bridge.recording.session.subprocess.check_output", side_effect=OSError):
                result = metadata()
        self.assertEqual(result["code_revision"], "unavailable")
        self.assertEqual(result["start_pose"], "0 0 0 0 0 1")
        self.assertEqual(len(result["world_sha256"]), 64)
