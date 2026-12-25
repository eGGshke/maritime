"""Isolated A/B/A' experiments; run from the project root after sourcing env.sh."""
import argparse
import json
import os
import socket
import subprocess
import sys
import time
import uuid
from contextlib import ExitStack
from pathlib import Path

from websockets.sync.client import connect

from tests.foxglove_bridge import FoxgloveTestClient, stop_process, PROTOCOL


def run_variant(group, variant, wind, seconds, directory):
    port_socket = socket.socket()
    port_socket.bind(("127.0.0.1", 0))
    port = port_socket.getsockname()[1]
    port_socket.close()
    env = dict(os.environ, GZ_PARTITION="environment_" + uuid.uuid4().hex,
               WAMV_PORT=str(port), WAMV_RECORD_DIR=str(directory),
               WAMV_SCENARIO_ID=group, WAMV_VARIANT=variant, GZ_IP="127.0.0.1")
    env.pop("WAMV_RECORD_DISABLE", None)
    home = (directory / "gazebo-home").resolve()
    home.mkdir(exist_ok=True)
    env["HOME"] = str(home)
    with ExitStack() as stack:
        def spawn(args):
            process = subprocess.Popen(args, env=env, start_new_session=True)
            stack.callback(stop_process, process)
            return process

        server = spawn(["gz", "sim", "-s", "-r", "-v", "2", "--render-engine-api-backend",
                        "metal", env["WORLD"]])
        bridge = spawn([sys.executable, "-B", "bridge.py"])
        deadline = time.monotonic() + 30
        while True:
            if server.poll() is not None or bridge.poll() is not None or time.monotonic() > deadline:
                raise RuntimeError("stand startup failed")
            try:
                ws = stack.enter_context(connect(f"ws://127.0.0.1:{port}", proxy=None,
                                                 subprotocols=[PROTOCOL], open_timeout=2, close_timeout=1))
                break
            except ConnectionRefusedError:
                time.sleep(.1)
        client = FoxgloveTestClient(ws)
        state_topic = "/sim/environment/state"
        metric_topic = "/wamv/environment/metrics"
        sim_topic = "/sim/state"
        client.subscribe(sim_topic, state_topic)
        client.wait_until(lambda: client.samples.get(sim_topic, {}).get("fresh") is True,
                          "fresh simulation", timeout=45)
        client.wait_until(lambda: metric_topic in client.channels, "pose metrics", timeout=20)
        client.subscribe(metric_topic)

        def command(target, action, values=None):
            data = {"target": target, "action": action}
            if values is not None:
                data["values"] = values
            reply = client.wait_reply(client.send_call("/sim/environment/control", data))
            assert reply["result"] == "accepted", (data, reply)
            def finished():
                factor = client.samples.get(state_topic, {}).get("factors", {}).get(target, {})
                return factor.get("operation_id") == reply["operation_id"] and factor.get("status") != "pending"
            client.wait_until(finished, str(data), timeout=10)
            result = client.samples[state_topic]["factors"][target]
            print(variant, data, result, flush=True)
            assert result["status"] in ("confirmed", "unverified"), result
            return result

        client.wait_until(lambda: bool(client.samples.get(state_topic, {}).get("factors", {})
                                       .get("waves", {}).get("baseline")), "wave baseline", timeout=20)

        if variant == "engines":
            engine_topics = {side: f"/wamv/engine/{side}/state" for side in ("left", "right")}
            client.subscribe(*engine_topics.values())
            for side, topic in engine_topics.items():
                reply = client.wait_reply(client.send_call("/wamv/engine/control",
                                                           {"engine": side, "action": "start"}))
                assert reply["result"] == "accepted", reply
                client.wait_until(lambda: client.samples.get(topic, {}).get("actual_running") is True,
                                  f"{side} rotating", timeout=15)
                client.unsubscribe(sim_topic)
                ws.close()
                with connect(f"ws://127.0.0.1:{port}", proxy=None, subprotocols=[PROTOCOL],
                             open_timeout=2, close_timeout=1) as new_ws:
                    client = FoxgloveTestClient(new_ws)
                    client.subscribe(topic)
                    client.wait_until(lambda: client.samples.get(topic, {}).get("actual_running") is True,
                                      f"{side} after reconnect", timeout=10)
                    reply = client.wait_reply(client.send_call("/wamv/engine/control",
                                                               {"engine": side, "action": "stop"}))
                    assert reply["result"] == "accepted", reply
                    client.wait_until(lambda: client.samples.get(topic, {}).get("actual_running") is False,
                                      f"{side} stopped", timeout=15)
                # Reconnect only the operator; the world and bridge remain unchanged.
                ws = stack.enter_context(connect(f"ws://127.0.0.1:{port}", proxy=None,
                                                 subprotocols=[PROTOCOL], open_timeout=2, close_timeout=1))
                client = FoxgloveTestClient(ws)
                client.subscribe(sim_topic, metric_topic, *engine_topics.values())
            return client.samples.get(metric_topic, {})

        command("wind", "set", {"east_mps": 0., "north_mps": wind})
        start = client.samples[sim_topic]["sim_s"]
        client.wait_until(lambda: client.samples[sim_topic]["sim_s"] >= start + seconds,
                          "measurement interval", timeout=seconds * 4 + 30)
        measurement = client.samples[metric_topic]
        command("wind", "reset")
        if variant == "B":
            command("current", "set", {"east_mps": .3, "north_mps": 0.})
            command("light", "set", {"diffuse_scale": .5})
            command("light", "reset")
            command("current", "reset")
            command("waves", "set", {"height_m": 1., "period_s": 5., "direction_deg": 90.})
            command("waves", "reset")
            reply = client.wait_reply(client.send_call("/sim/environment/control",
                {"target": "waves", "action": "set", "values": {"height_m": 1., "period_s": 0., "direction_deg": 0.}}))
            assert reply["result"] == "invalid", reply
            reply = client.wait_reply(client.send_call("/sim/control", {"action": "pause"}))
            assert reply["result"] == "accepted", reply
            client.wait_until(lambda: client.samples[sim_topic].get("stable_pause") is True,
                              "stable pause", timeout=10)
            reply = client.wait_reply(client.send_call("/sim/environment/control",
                {"target": "wind", "action": "set", "values": {"east_mps": 0., "north_mps": 1.}}))
            assert reply["result"] in ("rejected", "stale"), reply
            reply = client.wait_reply(client.send_call("/sim/control", {"action": "play"}))
            assert reply["result"] == "accepted", reply
        return measurement


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seconds", type=float, default=30)
    parser.add_argument("--directory", type=Path, default=Path("tests/fixtures/environment_runs"))
    args = parser.parse_args()
    args.directory.mkdir(parents=True, exist_ok=True)
    group = str(uuid.uuid4())
    result = {variant: run_variant(group, variant, wind, args.seconds, args.directory)
              for variant, wind in (("A", 0.), ("B", 3.), ("A-prime", 0.), ("engines", 0.))}
    (args.directory / "comparison.json").write_text(json.dumps(result, indent=2))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
