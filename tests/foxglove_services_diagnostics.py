"""Read advertised Foxglove services without sending any control requests."""
import argparse
import json
from time import monotonic

from websockets.sync.client import connect

from tests.foxglove_bridge import PROTOCOL

DEFAULT_URL = "ws://127.0.0.1:8766"
ADVERTISE_SERVICES = "advertiseServices"
TIMEOUT_S = 4


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default=DEFAULT_URL)
    args = parser.parse_args()

    with connect(args.url, proxy=None, subprotocols=[PROTOCOL], open_timeout=TIMEOUT_S) as ws:
        deadline = monotonic() + TIMEOUT_S
        while (remaining := deadline - monotonic()) > 0:
            try:
                frame = ws.recv(timeout=remaining)
            except TimeoutError:
                break
            if isinstance(frame, str):
                message = json.loads(frame)
                if message.get("op") == ADVERTISE_SERVICES:
                    print(json.dumps(message, ensure_ascii=False, indent=2))
                    return
    raise RuntimeError("No service advertisement received")


if __name__ == "__main__":
    main()
