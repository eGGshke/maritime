import logging
from multiprocessing import get_context
from threading import Lock

from gz.transport13 import Node
from gz.msgs10.boolean_pb2 import Boolean
from gz.msgs10.stringmsg_pb2 import StringMsg

from bridge.engine import (
    CONTROL_TOPICS, CONTROL_ERROR, IPC_ERROR,
    IPC_TIMEOUT_S, REQUEST_TIMEOUT_MS, SPAWN_METHOD,
    TRANSPORT_RESULTS, UNKNOWN, WORKER_JOIN_TIMEOUT_S,
)


def request_worker(connection, engine):
    logger = logging.getLogger(__name__)

    try:
        node = Node()

        while True:
            start = connection.recv()

            if start is None:
                return

            result = UNKNOWN

            try:
                ok, reply = node.request(
                    CONTROL_TOPICS[engine],
                    Boolean(data=start),
                    Boolean,
                    StringMsg,
                    REQUEST_TIMEOUT_MS,
                )

                if ok and reply.data in TRANSPORT_RESULTS:
                    result = reply.data

            except Exception:
                logger.exception(CONTROL_ERROR, engine, start)

            connection.send(result)

    except (EOFError, OSError):
        pass
    finally:
        connection.close()


class EngineRequestWorker:
    def __init__(self, engine):
        context = get_context(SPAWN_METHOD)

        self._engine = engine
        self._lock = Lock()
        self._closed = False
        self._pending = False
        self._connection, remote = context.Pipe()

        self._process = context.Process(
            target=request_worker,
            args=(remote, engine),
            daemon=True,
        )

        try:
            self._process.start()
        except BaseException:
            self._connection.close()
            raise
        finally:
            remote.close()

    def request(self, start):
        with self._lock:
            if self._closed or not self._process.is_alive():
                return UNKNOWN

            try:
                if self._pending:
                    if not self._connection.poll():
                        return UNKNOWN

                    self._connection.recv()
                    self._pending = False

                self._connection.send(start)
                self._pending = True

                if not self._connection.poll(IPC_TIMEOUT_S):
                    return UNKNOWN

                result = self._connection.recv()
                self._pending = False

                return result

            except (EOFError, OSError):
                logging.getLogger(__name__).exception(IPC_ERROR, self._engine)
                return UNKNOWN

    def close(self):
        with self._lock:
            if self._closed:
                return

            self._closed = True

            try:
                if self._process.is_alive():
                    self._connection.send(None)
            except (EOFError, OSError):
                pass

            self._process.join(WORKER_JOIN_TIMEOUT_S)

            if self._process.is_alive():
                self._process.terminate()
                self._process.join()

            self._connection.close()
