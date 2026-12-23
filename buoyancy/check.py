"""Verify two successive Foxglove frames via loopback."""
import json
from websockets.sync.client import connect

with connect("ws://127.0.0.1:8765", proxy=None, subprotocols=["foxglove.sdk.v1"]) as ws:
    while True:
        event = json.loads(ws.recv(timeout=5))
        channels = [c for c in event.get("channels", []) if c["topic"] == "/gazebo/float"]
        if channels:
            break
    ws.send(json.dumps({"op":"subscribe","subscriptions":[{"id":1,"channelId":channels[0]["id"]}]}))
    samples = []
    while len(samples) < 2:
        frame = ws.recv(timeout=5)
        if isinstance(frame, bytes) and frame[0] == 1:
            samples.append(json.loads(frame[13:]))
    print(samples)
    assert samples[1]["sim_s"] > samples[0]["sim_s"]
