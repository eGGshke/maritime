import argparse
import json
import os
import signal
from dataclasses import asdict
from threading import Event
from time import monotonic

from . import (
    ACCEPTED, ACTION, AGE_MS, CAMERA_SOCKET, CLI_DESCRIPTION, COMMAND_ARG, CONTROL_SOCKET, CONTROL_TIMEOUT_S,
    DURATION_ARG, ELAPSED_S, ENABLE, ENV_CAMERA_SOCKET, HOLD, MAIN, MANUAL, MAX_GAP_MS, MSG_DURATION, MSG_LOST,
    MSG_SERVICE_OFFLINE, MSG_START, MSG_UDP_BOUND, MSG_UDP_ERROR, MS_PER_S, OK, ORIENTATION, PACKETS_INTERVAL,
    PROBE, PROBE_DURATION_S, PROBE_PASSED, PROBE_REPORT_S, RECENTER, REJECTED, SERVE, STATUS, TICK_S,
)
from .controller import Camera, Controller
from .ipc import IPCError, Server, request
from .receiver import Config, Latest, Receiver


def probe(latest, done, duration, timeout):
    start = monotonic()
    previous = 0
    while not done.wait(min(PROBE_REPORT_S, max(0, duration - (monotonic() - start)))):
        head, count, rejected = latest.snapshot()
        print(json.dumps({ELAPSED_S: round(monotonic() - start, 1), ACCEPTED: count, REJECTED: rejected,
                          PACKETS_INTERVAL: count - previous, ORIENTATION: asdict(head) if head else None,
                          AGE_MS: round(MS_PER_S * (monotonic() - head.received_at)) if head else None,
                          MAX_GAP_MS: round(MS_PER_S * latest.gap())}))
        previous = count
        if monotonic() - start >= duration:
            break
    passed = not done.is_set() and latest.continuous(start, timeout)
    print(json.dumps({PROBE_PASSED: passed}))
    return 0 if passed else 1


def main():
    parser = argparse.ArgumentParser(description=CLI_DESCRIPTION)
    parser.add_argument(COMMAND_ARG, nargs="?", default=SERVE,
                        choices=(SERVE, PROBE, STATUS, ENABLE, RECENTER, HOLD.lower(), MANUAL.lower()))
    parser.add_argument(DURATION_ARG, type=int, default=PROBE_DURATION_S)
    args = parser.parse_args()
    if args.command not in (SERVE, PROBE):
        try:
            response = request(CONTROL_SOCKET, {ACTION: args.command}, CONTROL_TIMEOUT_S)
        except IPCError:
            print(MSG_SERVICE_OFFLINE)
            return 1
        print(json.dumps(response, ensure_ascii=False, indent=2))
        return 0 if response.get(OK) else 1
    if args.duration <= 0:
        parser.error(MSG_DURATION)
    done = Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: done.set())
    try:
        config = Config.from_env()
        latest = Latest(config.source)
        receiver = Receiver(config, latest)
    except (ValueError, OSError) as exc:
        print(MSG_UDP_ERROR.format(exc))
        return 1
    receiver.start()
    try:
        print(MSG_UDP_BOUND.format(config.host, config.port, config.source))
        if args.command == PROBE:
            return probe(latest, done, args.duration, config.timeout)
        controller = Controller(config, latest, Camera(os.environ.get(ENV_CAMERA_SOCKET, CAMERA_SOCKET)))
        server = None
        try:
            server = Server(CONTROL_SOCKET, lambda req: controller.command(req.get(ACTION)))
            print(MSG_START)
            while not done.wait(TICK_S):
                controller.tick()
        except (OSError, IPCError):
            print(MSG_LOST)
            return 1
        finally:
            if server is not None:
                server.close()
            controller.close()
    finally:
        receiver.close()
    return 0


if __name__ == MAIN:
    raise SystemExit(main())
