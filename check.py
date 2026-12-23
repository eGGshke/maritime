"""Verify successive WAM-V pose and battery samples via loopback."""
import json
import math
import os
from time import monotonic

from websockets.sync.client import connect


def read_samples(port, *, since_s=0.0):
    topics = {"/wamv/pose": 1, "/wamv/battery": 2}
    samples = {topic: [] for topic in topics}
    subscriptions = {}
    with connect(f"ws://127.0.0.1:{port}", proxy=None,
                 subprotocols=["foxglove.sdk.v1"]) as ws:
        deadline = monotonic() + 8
        while any(len(rows) < 2 for rows in samples.values()):
            try:
                timeout = deadline - monotonic()
                if timeout <= 0:
                    raise TimeoutError
                frame = ws.recv(timeout=timeout)
            except TimeoutError:
                missing = [key for key, rows in samples.items() if len(rows) < 2]
                raise TimeoutError(f"Нет двух сообщений от {missing}") from None
            if isinstance(frame, str):
                event = json.loads(frame)
                if event.get("op") != "advertise":
                    continue
                for channel in event["channels"]:
                    topic = channel["topic"]
                    if topic in topics and topics[topic] not in subscriptions:
                        sub_id = topics[topic]
                        subscriptions[sub_id] = topic
                        ws.send(json.dumps({"op": "subscribe", "subscriptions": [
                            {"id": sub_id, "channelId": channel["id"]}]}))
            elif frame[0] == 1:
                topic = subscriptions[int.from_bytes(frame[1:5], "little")]
                if len(samples[topic]) < 2:
                    sample = json.loads(frame[13:])
                    if sample["sim_s"] >= since_s:
                        samples[topic].append(sample)
    return samples


if __name__ == "__main__":
    data = read_samples(os.environ.get("WAMV_PORT", "8766"))
    for topic, rows in data.items():
        print(topic, rows)
        assert rows[1]["sim_s"] > rows[0]["sim_s"]
    for row in data["/wamv/battery"]:
        assert row["capacity_ah"] > 0 and row["voltage_v"] > 0
        assert 0 <= row["soc_pct"] <= 100 and math.isfinite(row["current_a"])
        assert math.isclose(row["soc_pct"], 100 * row["charge_ah"] / row["capacity_ah"],
                            abs_tol=0.0001)
