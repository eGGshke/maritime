import unittest
from types import SimpleNamespace
from unittest.mock import Mock, call, patch

from gz.msgs10.boolean_pb2 import Boolean
from gz.msgs10.empty_pb2 import Empty
from gz.msgs10.stringmsg_pb2 import StringMsg

from bridge.engine import request_worker as worker_module
from bridge.engine import transport as transport_module
from bridge.engine.request_worker import EngineRequestWorker, request_worker
from bridge.engine.transport import EngineTransport


LEFT, RIGHT = 'left', 'right'
ACCEPTED, REJECTED, BUSY, UNKNOWN = 'accepted', 'rejected', 'busy', 'unknown'
INVALID_REPLY = 'invalid-result'
LEFT_SERVICE = '/model/wamv/engine/left/control'
LEFT_HEARTBEAT = '/model/wamv/engine/left/heartbeat'
RIGHT_HEARTBEAT = '/model/wamv/engine/right/heartbeat'
SPAWN_METHOD = 'spawn'
REQUEST_TIMEOUT_MS = 1000
IPC_TIMEOUT_S = 2.0
WORKER_JOIN_TIMEOUT_S = 2.0
GET_CONTEXT = 'get_context'
NODE = 'Node'
REQUEST_WORKER = 'request_worker'
WORKER_CLASS = 'EngineRequestWorker'
STARTUP_ERROR = 'Worker startup failed'


def fake_request_worker(connection, engine):
    try:
        while True:
            start = connection.recv()
            if start is None:
                return
            connection.send(ACCEPTED if start and engine == LEFT else BUSY if start else ACCEPTED)
    finally:
        connection.close()


class EngineRequestWorkerTest(unittest.TestCase):
    def setUp(self):
        self.context = Mock()
        self.parent, self.remote = Mock(), Mock()
        self.process = Mock()
        self.process.is_alive.return_value = True
        self.context.Pipe.return_value = self.parent, self.remote
        self.context.Process.return_value = self.process

    def make_worker(self):
        with patch.object(worker_module, GET_CONTEXT, return_value=self.context) as get_context:
            worker = EngineRequestWorker(LEFT)
        get_context.assert_called_once_with(SPAWN_METHOD)
        self.context.Process.assert_called_once_with(target=request_worker, args=(self.remote, LEFT), daemon=True)
        self.process.start.assert_called_once_with()
        self.remote.close.assert_called_once_with()
        return worker

    def test_child_requests_use_node_without_subscriptions(self):
        connection = Mock()
        connection.recv.side_effect = (True, False, True, None)
        node = Mock()
        node.request.side_effect = (
            (True, SimpleNamespace(data=ACCEPTED)),
            (False, SimpleNamespace(data=ACCEPTED)),
            (True, SimpleNamespace(data=INVALID_REPLY)),
        )

        with patch.object(worker_module, NODE, return_value=node):
            request_worker(connection, LEFT)

        self.assertEqual(connection.send.call_args_list, [call(ACCEPTED), call(UNKNOWN), call(UNKNOWN)])
        self.assertEqual(node.request.call_args_list, [
            call(LEFT_SERVICE, Boolean(data=True), Boolean, StringMsg, REQUEST_TIMEOUT_MS),
            call(LEFT_SERVICE, Boolean(data=False), Boolean, StringMsg, REQUEST_TIMEOUT_MS),
            call(LEFT_SERVICE, Boolean(data=True), Boolean, StringMsg, REQUEST_TIMEOUT_MS),
        ])
        node.subscribe.assert_not_called()
        connection.close.assert_called_once_with()

    def test_late_reply_is_discarded_before_next_request(self):
        worker = self.make_worker()
        self.parent.poll.side_effect = (False, False, True, True)
        self.parent.recv.side_effect = (ACCEPTED, REJECTED)

        self.assertEqual(worker.request(True), UNKNOWN)
        self.assertEqual(worker.request(False), UNKNOWN)
        self.assertEqual(worker.request(False), REJECTED)

        self.assertEqual(self.parent.send.call_args_list, [call(True), call(False)])
        self.assertEqual(self.parent.poll.call_args_list, [call(IPC_TIMEOUT_S), call(), call(), call(IPC_TIMEOUT_S)])

    def test_close_terminates_unresponsive_process_once(self):
        worker = self.make_worker()
        worker.close()
        worker.close()

        self.parent.send.assert_called_once_with(None)
        self.process.terminate.assert_called_once_with()
        self.assertEqual(self.process.join.call_args_list, [call(WORKER_JOIN_TIMEOUT_S), call()])
        self.parent.close.assert_called_once_with()
        self.assertEqual(worker.request(True), UNKNOWN)

    def test_request_after_worker_exit_does_not_send(self):
        worker = self.make_worker()
        self.process.is_alive.return_value = False
        self.assertEqual(worker.request(True), UNKNOWN)
        self.parent.send.assert_not_called()

    def test_real_spawn_and_independent_pipes(self):
        try:
            with patch.object(worker_module, REQUEST_WORKER, fake_request_worker):
                left = EngineRequestWorker(LEFT)
                self.addCleanup(left.close)
                right = EngineRequestWorker(RIGHT)
                self.addCleanup(right.close)
        except PermissionError as error:
            self.skipTest(str(error))

        self.assertEqual(left.request(True), ACCEPTED)
        self.assertEqual(right.request(True), BUSY)
        self.assertEqual(left.request(False), ACCEPTED)
        self.assertEqual(right.request(False), ACCEPTED)
        left.close()
        right.close()
        self.assertFalse(left._process.is_alive())
        self.assertFalse(right._process.is_alive())


class EngineTransportTest(unittest.TestCase):
    def setUp(self):
        self.node = Mock()
        self.publishers = {LEFT_HEARTBEAT: Mock(), RIGHT_HEARTBEAT: Mock()}
        self.workers = {LEFT: Mock(), RIGHT: Mock()}
        for publisher in self.publishers.values():
            publisher.valid.return_value = True
            publisher.has_connections.return_value = True
            publisher.publish.return_value = True
        for worker in self.workers.values():
            worker.request.return_value = ACCEPTED
        self.node.advertise.side_effect = lambda topic, _type: self.publishers[topic]

    def test_service_calls_and_heartbeat_are_separated(self):
        with patch.object(transport_module, WORKER_CLASS, side_effect=self.workers.__getitem__):
            transport = EngineTransport(self.node)
        self.addCleanup(transport.close)

        self.assertEqual(transport.start(LEFT), ACCEPTED)
        self.assertEqual(transport.stop(RIGHT), ACCEPTED)
        self.assertTrue(transport.heartbeat(RIGHT))
        self.workers[LEFT].request.assert_called_once_with(True)
        self.workers[RIGHT].request.assert_called_once_with(False)
        self.node.request.assert_not_called()
        self.publishers[RIGHT_HEARTBEAT].publish.assert_called_once_with(Empty())
        self.publishers[LEFT_HEARTBEAT].publish.assert_not_called()

    def test_partial_initialization_closes_started_worker(self):
        with patch.object(transport_module, WORKER_CLASS, side_effect=(self.workers[LEFT], RuntimeError(STARTUP_ERROR))):
            with self.assertRaises(RuntimeError):
                EngineTransport(self.node)
        self.workers[LEFT].close.assert_called_once_with()
