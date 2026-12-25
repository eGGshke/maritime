import json
import struct
import tempfile
import unittest
from pathlib import Path

from bridge.recording.validation import validate, validate_file

MAGIC = b"\x89MCAP0\r\n"
JOURNAL = b"/sim/recording/events"


def record(op, payload):
    return struct.pack("<BQ", op, len(payload)) + payload


def fixture(path, *, broken=False, duplicate=False, no_end=False, version=1, rollback=False):
    data = MAGIC
    data += record(4, struct.pack("<HHI", 1, 0, len(JOURNAL)) + JOURNAL
                   + struct.pack("<I", 4) + b"json" + struct.pack("<I", 0))
    events = [
        ("episode_start", "/sim/recording/events", None, {"metadata": {"scenario_id": "test", "variant": "A"}}),
        ("sample", "/sim/state", 1., {}),
        ("sample", "/wamv/environment/metrics", .9, {"valid": True}),
        ("episode_end", "/sim/recording/events", 1., {"complete": True}),
    ]
    if rollback:
        events.insert(2, ("sample", "/sim/state", .5, {}))
    if no_end:
        events.pop()
    for seq, (kind, topic, sim_s, payload) in enumerate(events, 1):
        event = {"format_version": version, "session_id": "session", "episode_id": "episode",
                 "seq": 2 if duplicate and seq == 3 else seq, "recv_ns": seq * 100,
                 "kind": kind, "topic": topic, "sim_s": sim_s, "payload": payload}
        data += record(5, struct.pack("<HIQQ", 1, seq, seq, seq) + json.dumps(event).encode())
    data += record(15, bytes(4)) + record(2, bytes(20)) + MAGIC
    path.write_bytes(data[:-10] if broken else data)


class EpisodeValidationTest(unittest.TestCase):
    def test_good_corrupt_and_reproducibility(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as directory:
            good, broken, sequence = (Path(directory) / name for name in ("good.mcap", "broken.mcap", "seq.mcap"))
            fixture(good)
            fixture(broken, broken=True)
            fixture(sequence, duplicate=True)
            result = validate([good, broken, sequence])
            self.assertEqual(result, validate([sequence, good, broken]))
            self.assertTrue(validate_file(good)["episodes"][0]["analysis_ready"])
            self.assertFalse(validate_file(good)["episodes"][0]["action_ready"])
            self.assertIn("invalid_or_truncated_mcap", validate_file(broken)["reasons"])
            self.assertIn("sequence_gap_or_duplicate", validate_file(sequence)["reasons"])

    def test_sdk_roundtrip(self):
        from bridge.recording.session import RecordingSession

        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as directory:
            session = RecordingSession("roundtrip", directory=directory)
            session.world({"sim_s": 1.})
            session.record("/sim/state", {"sim_s": 1., "fresh": True})
            session.record("/wamv/environment/metrics", {"sim_s": 1., "valid": True})
            session.world({"sim_s": 0.})
            session.record("/sim/state", {"sim_s": 0., "fresh": True})
            session.record("/wamv/environment/metrics", {"sim_s": 0., "valid": True})
            session.close()
            report = validate_file(session.path)
            self.assertEqual(len(report["episodes"]), 2)
            self.assertTrue(all(ep["analysis_ready"] for ep in report["episodes"]), report)
            self.assertNotEqual(report["episodes"][0]["episode_id"], report["episodes"][1]["episode_id"])

    def test_incomplete_rollback_and_unknown_version(self):
        cases = (({"no_end": True}, "missing_episode_end"),
                 ({"version": 99}, "unknown_format_version"),
                 ({"rollback": True}, "world_time_rollback"))
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as directory:
            for index, (options, reason) in enumerate(cases):
                with self.subTest(reason=reason):
                    path = Path(directory) / f"case-{index}.mcap"
                    fixture(path, **options)
                    result = validate_file(path)["episodes"][0]
                    self.assertFalse(result["analysis_ready"])
                    self.assertIn(reason, result["reasons"])
