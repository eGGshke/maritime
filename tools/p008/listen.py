"""Приём единого потока событий без доступа к управлению."""

import argparse
import json
import struct
import sys
import time

from websockets.exceptions import WebSocketException
from websockets.sync.client import connect

from bridge.recording import JOURNAL_TOPIC, SEQ, SESSION_ID, TOPIC
from . import (
    ADVERTISE, BAD_SERVER, CAPABILITIES, CHANNEL_ID, CHANNELS, EVENT_GAP, ID, JSON_SEPARATORS,
    MAIN, MESSAGE_DATA, MESSAGE_HEADER, OP, PROTOCOL, PUBLISH, RETRY_S, SERVER_INFO, SERVICES,
    STREAM_DESCRIPTION, STREAM_FAILED, STREAM_TIMEOUT_S, SUBSCRIBE, SUBSCRIPTION_ID, SUBSCRIPTIONS, URL_ARG, WRITABLE,
)

HEADER = struct.Struct(MESSAGE_HEADER)


def verify_observer(ws, timeout):
    info = json.loads(ws.recv(timeout=timeout))
    if info.get(OP) != SERVER_INFO:
        raise ValueError(BAD_SERVER)
    if {SERVICES, PUBLISH}.intersection(info[CAPABILITIES]):
        raise ValueError(WRITABLE)


def events(ws):
    verify_observer(ws, STREAM_TIMEOUT_S)
    subscribed = False
    while True:
        frame = ws.recv(timeout=STREAM_TIMEOUT_S)
        if isinstance(frame, str):
            info = json.loads(frame)
            if info.get(OP) == ADVERTISE and not subscribed:
                for channel in info[CHANNELS]:
                    if channel[TOPIC] == JOURNAL_TOPIC:
                        subscription = {ID: SUBSCRIPTION_ID, CHANNEL_ID: channel[ID]}
                        ws.send(json.dumps({OP: SUBSCRIBE, SUBSCRIPTIONS: [subscription]}))
                        subscribed = True
                        break
        elif subscribed and len(frame) >= HEADER.size:
            opcode, subscription_id, _ = HEADER.unpack_from(frame)
            if opcode == MESSAGE_DATA and subscription_id == SUBSCRIPTION_ID:
                yield json.loads(frame[HEADER.size:])


def listen(url):
    session, expected = None, 1
    while True:
        try:
            with connect(url, subprotocols=[PROTOCOL], proxy=None, open_timeout=STREAM_TIMEOUT_S) as ws:
                for event in events(ws):
                    if event[SESSION_ID] != session:
                        session, expected = event[SESSION_ID], 1
                    if event[SEQ] != expected:
                        print(EVENT_GAP.format(session, expected, event[SEQ]), file=sys.stderr)
                    expected = event[SEQ] + 1
                    print(json.dumps(event, ensure_ascii=False, separators=JSON_SEPARATORS), flush=True)
        except BrokenPipeError:
            return
        except (OSError, WebSocketException) as error:
            print(STREAM_FAILED.format(error), file=sys.stderr)
            time.sleep(RETRY_S)


def main():
    parser = argparse.ArgumentParser(description=STREAM_DESCRIPTION)
    parser.add_argument(URL_ARG)
    try:
        listen(parser.parse_args().url)
    except KeyboardInterrupt:
        pass
    except ValueError as error:
        sys.exit(str(error))


if __name__ == MAIN:
    main()
