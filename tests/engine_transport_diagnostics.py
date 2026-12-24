import argparse
import time
from threading import Event, Lock, Thread

from gz.msgs10.boolean_pb2 import Boolean
from gz.msgs10.stringmsg_pb2 import StringMsg
from gz.msgs10.world_stats_pb2 import WorldStatistics
from gz.transport13 import Node

from bridge.engine.transport import EngineTransport
from tests import CONTROL_TOPICS, REQUEST_TIMEOUT_MS, WORLD_STATS


MAIN_MODULE = '__main__'
BASELINE_S = 3.0
PROBE_INTERVAL_S = 0.02
PROBE_SERVICE = '/maritime/diagnostics/nonexistent_service'
SUBSCRIBE_ERROR = 'Cannot subscribe to world statistics'
BASELINE_LOG = 'Baseline: %.3f s; stats=%d; Python ticks=%d'
REQUEST_LOG = '%s: ok=%s; reply=%r; duration=%.3f s; stats=%d; Python ticks=%d'
REQUEST_ONLY_FLAG = '--request-only'
REQUEST_ONLY_HELP = 'Call stop services without any Gazebo subscriptions in this process'
ISOLATED_FLAG = '--isolated'
ISOLATED_HELP = 'Call stop services through the isolated EngineTransport workers'
ENGINE_NAMES = ('left', 'right')
ISOLATED_LOG = '%s: result=%s; duration=%.3f s; stats=%d; Python ticks=%d'
STORE_TRUE = 'store_true'


class Activity:
    def __init__(self):
        self._lock = Lock()
        self._stats = []
        self._ticks = []

    def on_stats(self, _msg):
        with self._lock:
            self._stats.append(time.monotonic())

    def probe(self, shutdown):
        while not shutdown.is_set():
            with self._lock:
                self._ticks.append(time.monotonic())
            shutdown.wait(PROBE_INTERVAL_S)

    def counts(self, start, end):
        with self._lock:
            stats = sum(start <= stamp <= end for stamp in self._stats)
            ticks = sum(start <= stamp <= end for stamp in self._ticks)
        return stats, ticks


def observe_request(node, activity, service):
    start = time.monotonic()
    ok, reply = node.request(service, Boolean(data=False), Boolean, StringMsg, REQUEST_TIMEOUT_MS)
    end = time.monotonic()
    stats, ticks = activity.counts(start, end)
    print(REQUEST_LOG % (service, ok, reply.data, end - start, stats, ticks), flush=True)


def observe_isolated_requests(node, activity):
    transport = EngineTransport(node)

    try:
        for engine in ENGINE_NAMES:
            start = time.monotonic()
            result = transport.stop(engine)
            end = time.monotonic()
            stats, ticks = activity.counts(start, end)
            print(ISOLATED_LOG % (engine, result, end - start, stats, ticks), flush=True)
    finally:
        transport.close()


def main():
    parser = argparse.ArgumentParser()
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument(REQUEST_ONLY_FLAG, action=STORE_TRUE, help=REQUEST_ONLY_HELP)
    modes.add_argument(ISOLATED_FLAG, action=STORE_TRUE, help=ISOLATED_HELP)
    args = parser.parse_args()
    node = Node()
    activity = Activity()

    if args.request_only:
        time.sleep(BASELINE_S)
        for service in CONTROL_TOPICS:
            observe_request(node, activity, service)
        return

    if not node.subscribe(WorldStatistics, WORLD_STATS, activity.on_stats):
        raise RuntimeError(SUBSCRIBE_ERROR)

    shutdown = Event()
    worker = Thread(target=activity.probe, args=(shutdown,))
    worker.start()

    try:
        start = time.monotonic()
        time.sleep(BASELINE_S)
        end = time.monotonic()
        stats, ticks = activity.counts(start, end)
        print(BASELINE_LOG % (end - start, stats, ticks), flush=True)

        if args.isolated:
            observe_isolated_requests(node, activity)
        else:
            for service in (*CONTROL_TOPICS, PROBE_SERVICE):
                observe_request(node, activity, service)
    finally:
        shutdown.set()
        worker.join()


if __name__ == MAIN_MODULE:
    main()
