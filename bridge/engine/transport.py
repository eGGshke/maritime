import logging

from gz.msgs10.empty_pb2 import Empty

from bridge.engine import (
    ADVERTISE_ERROR, ENGINES, HEARTBEAT_ERROR,
    HEARTBEAT_TOPICS, UNKNOWN, UNKNOWN_RESULT,
)
from bridge.engine.request_worker import EngineRequestWorker


class EngineTransport:
    def __init__(self, node):
        self._node = node
        self._logger = logging.getLogger(__name__)
        self._publishers = {}
        self._workers = {}

        try:
            for engine in ENGINES:
                publisher = node.advertise(HEARTBEAT_TOPICS[engine], Empty)

                if not publisher.valid():
                    raise RuntimeError(ADVERTISE_ERROR.format(engine))

                self._publishers[engine] = publisher

            for engine in ENGINES:
                self._workers[engine] = EngineRequestWorker(engine)

        except BaseException:
            self.close()
            raise

    def start(self, engine):
        return self._request(engine, True)

    def stop(self, engine):
        return self._request(engine, False)

    def _request(self, engine, start):
        result = self._workers[engine].request(start)

        if result == UNKNOWN:
            self._logger.warning(UNKNOWN_RESULT, engine)

        return result

    def heartbeat(self, engine):
        try:
            publisher = self._publishers[engine]

            if publisher.has_connections() and publisher.publish(Empty()):
                return True

        except Exception:
            self._logger.exception(HEARTBEAT_ERROR, engine)
            return False

        self._logger.warning(HEARTBEAT_ERROR, engine)
        return False

    def close(self):
        for worker in self._workers.values():
            worker.close()
