import logging

from gz.msgs10.boolean_pb2 import Boolean
from gz.msgs10.empty_pb2 import Empty
from gz.msgs10.stringmsg_pb2 import StringMsg

from bridge.engine import (
    ADVERTISE_ERROR,
    CONTROL_ERROR,
    CONTROL_TOPICS,
    ENGINES,
    HEARTBEAT_ERROR,
    HEARTBEAT_TOPICS,
    REQUEST_TIMEOUT_MS,
    TRANSPORT_RESULTS,
    UNKNOWN,
    UNKNOWN_RESULT,
)


class EngineTransport:
    def __init__(self, node):
        self._node = node
        self._logger = logging.getLogger(__name__)
        self._publishers = {}

        for engine in ENGINES:
            publisher = node.advertise(HEARTBEAT_TOPICS[engine], Empty)

            if not publisher.valid():
                raise RuntimeError(ADVERTISE_ERROR.format(engine))

            self._publishers[engine] = publisher

    def start(self, engine):
        return self._request(engine, True)

    def stop(self, engine):
        return self._request(engine, False)

    def _request(self, engine, start):
        try:
            ok, reply = self._node.request(
                CONTROL_TOPICS[engine],
                Boolean(data=start),
                Boolean,
                StringMsg,
                REQUEST_TIMEOUT_MS,
            )

            if ok and reply.data in TRANSPORT_RESULTS:
                return reply.data

        except Exception:
            self._logger.exception(CONTROL_ERROR, engine, start)
            return UNKNOWN

        self._logger.warning(UNKNOWN_RESULT, engine)
        return UNKNOWN

    def heartbeat(self, engine):
        try:
            publisher = self._publishers[engine]

            if publisher.has_connections():
                if publisher.publish(Empty()):
                    return True

        except Exception:
            self._logger.exception(HEARTBEAT_ERROR, engine)
            return False

        self._logger.warning(HEARTBEAT_ERROR, engine)
        return False
