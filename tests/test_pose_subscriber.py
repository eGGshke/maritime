import io
import unittest
from contextlib import redirect_stdout

from gz.msgs10.pose_v_pb2 import Pose_V

from exercises.pose_subscriber import PosePrinter


def frame(sec, nsec=0, names=("wamv",)):
    msg = Pose_V()
    msg.header.stamp.sec = sec
    msg.header.stamp.nsec = nsec
    for index, name in enumerate(names):
        pose = msg.pose.add(name=name, id=index + 1)
        pose.position.x = index
        pose.position.y = 2.5
        pose.position.z = -0.125
    return msg


def output(*messages):
    printer = PosePrinter()
    with redirect_stdout(io.StringIO()) as stream:
        for msg in messages:
            printer.on_pose(msg)
    return stream.getvalue().splitlines()


class PosePrinterTest(unittest.TestCase):
    def test_selects_model_by_name(self):
        lines = output(frame(2, 500_000_000, ("base_link", "wamv")), frame(4))
        self.assertEqual(lines, [
            "[2.500 с] wamv | X: 1.000 | Y: 2.500 | Z: -0.125 м",
            "[4.000 с] wamv | X: 0.000 | Y: 2.500 | Z: -0.125 м",
        ])

    def test_missing_model_does_not_delay_next_print(self):
        lines = output(frame(1, names=("base_link",)), frame(1, 4_000_000))
        self.assertEqual(len(lines), 1)
        self.assertTrue(lines[0].startswith("[1.004 с] wamv"))

    def test_pause_and_one_second_boundary(self):
        lines = output(frame(0), frame(0), frame(0, 999_999_999), frame(1))
        self.assertEqual(len(lines), 2)
        self.assertTrue(lines[0].startswith("[0.000 с]"))
        self.assertTrue(lines[1].startswith("[1.000 с]"))

    def test_restart_prints_first_pose_again(self):
        lines = output(frame(35), frame(0), frame(0, 4_000_000))
        self.assertEqual(len(lines), 2)
        self.assertTrue(lines[1].startswith("[0.000 с]"))
