"""Проверка поведения клиента без запуска Gazebo."""
import unittest
from unittest.mock import Mock, patch

from exercises import topic_service as lesson


class TopicServiceTest(unittest.TestCase):
    @patch.object(lesson.time, "sleep", return_value=None)
    def test_release_after_heartbeat(self, sleep):
        keys = Mock()
        lesson.forward(keys)
        values = [call.args[0].data for call in keys.publish.call_args_list]
        self.assertEqual(values, [1] * 40 + [0])
        self.assertEqual(sleep.call_count, 40)

    def test_release_on_interruption(self):
        keys = Mock()
        keys.publish.side_effect = [KeyboardInterrupt, True]
        with self.assertRaises(KeyboardInterrupt):
            lesson.forward(keys)
        self.assertEqual(keys.publish.call_args.args[0].data, 0)

    def test_request_failure_is_not_retried(self):
        node = Mock()
        node.request.return_value = (False, None)
        with self.assertRaisesRegex(RuntimeError, "не удался"):
            lesson.control(node, lesson.WorldControl(pause=True))
        node.request.assert_called_once()

    def test_negative_reply(self):
        node = Mock()
        node.request.return_value = (True, lesson.Boolean(data=False))
        with self.assertRaisesRegex(RuntimeError, "отклонил"):
            lesson.control(node, lesson.WorldControl(pause=True))

    def test_wait_skips_backlog_and_nonmatching_stats(self):
        inbox = lesson.SimpleQueue()
        inbox.put((9, lesson.WorldStatistics(paused=True, iterations=10)))
        inbox.put((10, lesson.WorldStatistics(paused=False, iterations=20)))
        inbox.put((11, lesson.WorldStatistics(paused=True, iterations=30)))
        with patch.object(lesson.time, "monotonic", return_value=10):
            result = lesson.fresh(inbox, lambda s: s.paused)
        self.assertEqual(result.iterations, 30)
