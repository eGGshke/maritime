"""Проверки объединённого моста только на искусственных сообщениях и сервисах."""

import asyncio
import json
from pathlib import Path
import struct
import unittest
from unittest.mock import patch

from websockets.asyncio.client import connect
from websockets.asyncio.server import serve

from tools.maritime_bridge.router import Router
from tools.maritime_bridge.server import Session, Kind, start_server


ROOT = Path(__file__).resolve().parents[1]
LOOPBACK = "127.0.0.1"
URL = "ws://127.0.0.1:{}"
PROTOCOL = "foxglove.sdk.v1"
LEGACY_PROTOCOL = "foxglove.websocket.v1"
ROS = "ros2"
MAV = "mavlink"
ROS_TOPIC = "/mavros/state"
MAV_TOPIC = "/mavlink/HEARTBEAT"
ROS_SERVICE = "/mavros/cmd/command"
ARM_SERVICE = "/mavros/cmd/arming"
CAMERA_SERVICE = "/bekt/camera/control"
CAMERA_TYPE = "maritime_camera_interfaces/srv/CameraControl"
CAMERA_TOPIC = "/bekt/camera/image_raw/compressed"
MAV_SERVICE = "/mavlink/servo/control"
OTHER_SERVICE = "/not_allowed"
ROS_TYPE = "mavros_msgs/srv/CommandLong"
MAV_TYPE = "ServoControl"
REMOTE_ID = 7
CLIENT_SUB = 31
CLIENT_CALL = 42
TIMESTAMP = 1798558083782995862
CDR = b"cdr"
JSON = b"json"
CDR_PAYLOAD = b"\x00\x01\x00\x00\xaa\xbb\xcc\xdd"
JSON_PAYLOAD = b'{"fixture":true}'
CDR_RESPONSE = b"\x00\x01\x00\x00\x01\x00"
JSON_RESPONSE = b'{"result":"disabled"}'
HEADER = struct.Struct("<BIII")
DATA_HEADER = struct.Struct("<BIQ")
INFO = {"op": "serverInfo", "name": "fixture", "capabilities": ["services"], "supportedEncodings": ["json", "cdr"]}
READ_ONLY = {**INFO, "capabilities": []}
WAIT_S = 5
CLOCK = "tools.maritime_bridge.router.monotonic"
LAYOUT_FILES = (ROOT / "foxglove" / "Maritime.json", ROOT / "lichtblick" / "Maritime.json")
SERVICES_EXPECTED = {ROS_SERVICE, ARM_SERVICE, MAV_SERVICE}
CHECK_TAB = "Проверка связи · 8768"
CHECK_TOPICS = {"/mavlink/ATTITUDE", "/mavlink/HEARTBEAT", "/mavros/imu/data", "/mavros/state"}
CHECK_ROS_REQUEST = {"broadcast": False, "command": 512, "confirmation": 0, "param1": 148.0}
CHECK_MAV_REQUEST = {"position": "A"}


def as_json(value):
    return json.dumps(value)


def event(op, **fields):
    return as_json({"op": op, **fields})


def advertisement(topic, encoding):
    return event("advertise", channels=[{"id": REMOTE_ID, "topic": topic, "encoding": encoding,
                                          "schemaName": "fixture", "schema": "fixture"}])


def service(name, schema_type, remote_id=REMOTE_ID):
    return event("advertiseServices", services=[{"id": remote_id, "name": name, "type": schema_type}])


def message(op, service_id, call_id, encoding, payload):
    return HEADER.pack(op, service_id, call_id, len(encoding)) + encoding + payload


def advertised(actions, field):
    return json.loads(actions[-1][1])[field][0]


class RouterTest(unittest.TestCase):
    def setUp(self):
        self.router = Router()
        for source in (ROS, MAV):
            self.router.source_frame(source, as_json(INFO))
        self.ros_channel = advertised(self.router.source_frame(ROS, advertisement(ROS_TOPIC, "cdr")), "channels")["id"]
        self.mav_channel = advertised(self.router.source_frame(MAV, advertisement(MAV_TOPIC, "json")), "channels")["id"]
        self.ros_service = advertised(self.router.source_frame(ROS, service(ROS_SERVICE, ROS_TYPE)), "services")["id"]
        self.mav_service = advertised(self.router.source_frame(MAV, service(MAV_SERVICE, MAV_TYPE)), "services")["id"]

    def test_channel_id_collision_and_binary_payload(self):
        self.assertNotEqual(self.ros_channel, self.mav_channel)
        actions = self.router.client_frame(event("subscribe", subscriptions=[{"id": CLIENT_SUB, "channelId": self.ros_channel},
                                                                              {"id": CLIENT_SUB + 1, "channelId": self.mav_channel}]))
        for expected, client_id, (source, frame) in zip((ROS, MAV), (CLIENT_SUB, CLIENT_SUB + 1), actions):
            sub = json.loads(frame)["subscriptions"][0]
            self.assertEqual(source, expected)
            self.assertEqual(sub["channelId"], REMOTE_ID)
            incoming = DATA_HEADER.pack(1, sub["id"], TIMESTAMP) + CDR_PAYLOAD
            self.assertEqual(self.router.source_frame(source, incoming), [(None, DATA_HEADER.pack(1, client_id, TIMESTAMP) + CDR_PAYLOAD)])
        old = json.loads(actions[0][1])["subscriptions"][0]["id"]
        self.router.client_frame(event("unsubscribe", subscriptionIds=[CLIENT_SUB]))
        self.assertEqual(self.router.source_frame(ROS, DATA_HEADER.pack(1, old, TIMESTAMP) + CDR_PAYLOAD), [])

    def test_service_calls_preserve_payload_and_route_once(self):
        self.assertNotEqual(self.ros_service, self.mav_service)
        for local, source, encoding, payload in ((self.ros_service, ROS, CDR, CDR_PAYLOAD),
                                                  (self.mav_service, MAV, JSON, JSON_PAYLOAD)):
            request = message(2, local, CLIENT_CALL, encoding, payload)
            actions = self.router.client_frame(request)
            self.assertEqual(len(actions), 1)
            self.assertEqual(actions[0][0], source)
            _, remote, remote_call, length = HEADER.unpack_from(actions[0][1])
            self.assertEqual((remote, length), (REMOTE_ID, len(encoding)))
            self.assertEqual(actions[0][1][HEADER.size:], encoding + payload)
            self.assertIsNone(self.router.client_frame(request)[0][0])
            wrong_source = MAV if source == ROS else ROS
            reply = message(3, remote, remote_call, encoding, payload)
            self.assertEqual(self.router.source_frame(wrong_source, reply), [])
            self.assertEqual(self.router.source_frame(source, reply), [(None, message(3, local, CLIENT_CALL, encoding, payload))])
            self.assertEqual(self.router.source_frame(source, reply), [])

    def test_disconnection_fails_pending_and_never_reuses_id(self):
        request = message(2, self.ros_service, CLIENT_CALL, CDR, CDR_PAYLOAD)
        _, _, old_call, _ = HEADER.unpack_from(self.router.client_frame(request)[0][1])
        events = [json.loads(frame) for _, frame in self.router.disconnect(ROS)]
        failure = next(item for item in events if item["op"] == "serviceCallFailure")
        self.assertEqual((failure["callId"], failure["serviceId"]), (CLIENT_CALL, self.ros_service))
        self.assertIn(self.mav_service, self.router.services)
        self.router.source_frame(ROS, as_json(INFO))
        new_id = advertised(self.router.source_frame(ROS, service(ROS_SERVICE, ROS_TYPE)), "services")["id"]
        self.assertNotEqual(new_id, self.ros_service)
        self.assertIsNone(self.router.client_frame(request)[0][0])
        self.assertEqual(self.router.source_frame(ROS, message(3, REMOTE_ID, old_call, CDR, CDR_RESPONSE)), [])
        self.assertEqual(self.router.calls, {})

    def test_allowlist_and_read_only(self):
        self.assertEqual(self.router.source_frame(ROS, service(OTHER_SERVICE, ROS_TYPE, REMOTE_ID + 1)), [])
        self.assertEqual(self.router.source_frame(MAV, service(ROS_SERVICE, ROS_TYPE, REMOTE_ID + 1)), [])
        self.router.disconnect(ROS)
        self.router.source_frame(ROS, as_json(READ_ONLY))
        self.assertEqual(self.router.source_frame(ROS, service(ROS_SERVICE, ROS_TYPE)), [])
        self.assertIsNone(self.router.client_frame(message(2, self.ros_service, CLIENT_CALL, CDR, CDR_PAYLOAD))[0][0])

    def test_camera_service_is_only_routed_to_ros2(self):
        self.assertEqual(self.router.source_frame(MAV, service(CAMERA_SERVICE, CAMERA_TYPE, REMOTE_ID + 1)), [])
        accepted = self.router.source_frame(ROS, service(CAMERA_SERVICE, CAMERA_TYPE, REMOTE_ID + 1))
        local_id = advertised(accepted, "services")["id"]
        actions = self.router.client_frame(message(2, local_id, CLIENT_CALL, CDR, CDR_PAYLOAD))
        self.assertEqual(actions[0][0], ROS)
        self.assertEqual(HEADER.unpack_from(actions[0][1])[1], REMOTE_ID + 1)

    def test_upstream_failure_remaps_call_id_and_timeout(self):
        with patch(CLOCK, return_value=0):
            request = message(2, self.mav_service, CLIENT_CALL, JSON, JSON_PAYLOAD)
            _, _, remote_call, _ = HEADER.unpack_from(self.router.client_frame(request)[0][1])
        error = event("serviceCallFailure", serviceId=REMOTE_ID, callId=remote_call, message="fixture failure")
        payload = json.loads(self.router.source_frame(MAV, error)[0][1])
        self.assertEqual((payload["serviceId"], payload["callId"], payload["message"]),
                         (self.mav_service, CLIENT_CALL, "fixture failure"))
        with patch(CLOCK, return_value=0):
            self.router.client_frame(request)
        with patch(CLOCK, return_value=61):
            expired = self.router.expire()
        self.assertEqual(len(expired), 1)
        self.assertEqual(self.router.calls, {})


class LayoutTest(unittest.TestCase):
    def test_camera_tab_preserves_existing_panels(self):
        for path in LAYOUT_FILES:
            with self.subTest(path=path):
                layout = json.loads(path.read_text())
                configs = layout["configById"]
                tab, = [item for item in configs[layout["layout"]]["tabs"] if item["title"] == "Камера"]
                image, ptz = tab["layout"]["first"], tab["layout"]["second"]
                self.assertEqual(image, "Image!maritimeCamera")
                self.assertEqual(ptz, "maritime.actuators.CameraPTZ!cameraPtz")
                self.assertEqual(configs[image]["imageMode"]["imageTopic"], "/bekt/camera/image_raw/compressed")
                self.assertNotIn("serviceName", configs[ptz])
                self.assertNotIn("requestPayload", configs[ptz])

    def test_check_tab_has_both_sources_and_fixed_diagnostic_requests(self):
        for path in LAYOUT_FILES:
            with self.subTest(path=path):
                layout = json.loads(path.read_text())
                configs = layout["configById"]
                tabs = [tab for tab in configs[layout["layout"]]["tabs"] if tab["title"] == CHECK_TAB]
                self.assertEqual(len(tabs), 1)

                def panels(node):
                    if isinstance(node, dict):
                        yield from panels(node["first"])
                        yield from panels(node["second"])
                    else:
                        yield configs[node]

                values = list(panels(tabs[0]["layout"]))
                self.assertEqual(len(values), 6)
                self.assertEqual({value["topicPath"] for value in values if "topicPath" in value}, CHECK_TOPICS)
                calls = {value["serviceName"]: value for value in values if "serviceName" in value}
                self.assertEqual(set(calls), {MAV_SERVICE, ROS_SERVICE})
                self.assertEqual(json.loads(calls[MAV_SERVICE]["requestPayload"]), CHECK_MAV_REQUEST)
                self.assertEqual(json.loads(calls[ROS_SERVICE]["requestPayload"]), CHECK_ROS_REQUEST)
                self.assertFalse(any(value["editingMode"] for value in calls.values()))
                self.assertIn("MAVLINK_SERVO_ENABLE=0", calls[MAV_SERVICE]["foxglovePanelTitle"])

    def test_combined_layouts_keep_control_panels_and_references(self):
        for path in LAYOUT_FILES:
            with self.subTest(path=path):
                layout = json.loads(path.read_text())
                configs = layout["configById"]
                visited = set()

                def visit(node):
                    if isinstance(node, dict):
                        visit(node["first"])
                        visit(node["second"])
                    else:
                        self.assertNotIn(node, visited)
                        visited.add(node)
                        for tab in configs[node].get("tabs", []):
                            visit(tab["layout"])

                visit(layout["layout"])
                self.assertEqual(visited, set(configs))
                self.assertEqual({value["serviceName"] for value in configs.values() if "serviceName" in value}, SERVICES_EXPECTED)
                self.assertEqual(json.loads(configs["CallService!ros2Arm"]["requestPayload"]), {"value": True})
                self.assertEqual(json.loads(configs["CallService!ros2Disarm"]["requestPayload"]), {"value": False})
                self.assertIn("maritime.actuators.Rudder!ros2Rudder", configs)
                self.assertIn("maritime.actuators.Servo!ros2Servo", configs)


class WebSocketTest(unittest.IsolatedAsyncioTestCase):
    async def test_video_queue_keeps_only_latest_preserving_other_events(self):
        session = Session(None, {})
        session.router.source_frame(ROS, as_json(INFO))
        channel = advertised(session.router.source_frame(ROS, advertisement(CAMERA_TOPIC, "cdr")), "channels")
        actions = session.router.client_frame(event("subscribe", subscriptions=[{"id": CLIENT_SUB, "channelId": channel["id"]}]))
        remote_id = json.loads(actions[0][1])["subscriptions"][0]["id"]
        socket = object()
        frames = [DATA_HEADER.pack(1, remote_id, TIMESTAMP + offset) + CDR_PAYLOAD for offset in range(3)]
        for frame in frames:
            await session._source_event(ROS, socket, frame)
        await session._source_event(ROS, socket, as_json(INFO))
        self.assertEqual(session.events.qsize(), 2)
        marker = session.events.get_nowait()
        self.assertEqual(marker.kind, Kind.VIDEO)
        newest = session.video.pop((marker.source, marker.socket, marker.video_id))
        self.assertEqual(newest.frame, frames[-1])
        self.assertEqual(session.events.get_nowait().frame, as_json(INFO))

    async def test_upstream_reconnect_does_not_repeat_pending_call(self):
        requests = []

        async def upstream(socket):
            await socket.send(as_json(INFO))
            await socket.send(service(ROS_SERVICE, ROS_TYPE))
            async for frame in socket:
                requests.append(frame)
                await socket.close()

        async with serve(upstream, LOOPBACK, 0, subprotocols=[PROTOCOL]) as ros:
            async with await start_server({ROS: URL.format(ros.sockets[0].getsockname()[1])}, 0) as bridge:
                async with connect(URL.format(bridge.sockets[0].getsockname()[1]), subprotocols=[PROTOCOL], proxy=None) as ws:
                    async with asyncio.timeout(WAIT_S):
                        local_id = None
                        failure = False
                        while True:
                            item = json.loads(await ws.recv())
                            if item["op"] == "advertiseServices":
                                new_id = item["services"][0]["id"]
                                if local_id is not None:
                                    self.assertTrue(failure)
                                    self.assertNotEqual(local_id, new_id)
                                    break
                                local_id = new_id
                                await ws.send(message(2, local_id, CLIENT_CALL, CDR, CDR_PAYLOAD))
                            if item["op"] == "serviceCallFailure":
                                self.assertEqual(item["callId"], CLIENT_CALL)
                                failure = True
        self.assertEqual(len(requests), 1)

    async def test_real_sdk_json_service_stays_disabled(self):
        import foxglove

        received = []

        def handler(request):
            received.append(request.payload)
            return JSON_RESPONSE

        schema = foxglove.Schema(name="Fixture", encoding="jsonschema", data=b'{"type":"object"}')
        message_schema = foxglove.MessageSchema(encoding="json", schema=schema)
        service_schema = foxglove.ServiceSchema(MAV_TYPE, request=message_schema, response=message_schema)
        sdk = foxglove.start_server(host=LOOPBACK, port=0, capabilities=[foxglove.Capability.Services],
                                    supported_encodings=["json"], services=[foxglove.Service(MAV_SERVICE, schema=service_schema, handler=handler)])
        self.addCleanup(sdk.stop)
        async with await start_server({MAV: URL.format(sdk.port)}, 0) as bridge:
            async with connect(URL.format(bridge.sockets[0].getsockname()[1]), subprotocols=[PROTOCOL], proxy=None) as ws:
                async with asyncio.timeout(WAIT_S):
                    while True:
                        item = json.loads(await ws.recv())
                        if item["op"] == "advertiseServices":
                            service_id = item["services"][0]["id"]
                            break
                    await ws.send(message(2, service_id, CLIENT_CALL, JSON, JSON_PAYLOAD))
                    self.assertEqual(await ws.recv(), message(3, service_id, CLIENT_CALL, JSON, JSON_RESPONSE))
        self.assertEqual(received, [JSON_PAYLOAD])

    async def test_two_fake_sources_and_one_client(self):
        requests = []

        def upstream(source, topic, name, encoding, reply):
            async def handle(socket):
                await socket.send(as_json(INFO))
                await socket.send(advertisement(topic, encoding.decode()))
                await socket.send(service(name, ROS_TYPE if source == ROS else MAV_TYPE))
                async for frame in socket:
                    if isinstance(frame, str):
                        subscription = json.loads(frame)["subscriptions"][0]
                        await socket.send(DATA_HEADER.pack(1, subscription["id"], TIMESTAMP) + reply)
                    else:
                        _, remote_service, call_id, length = HEADER.unpack_from(frame)
                        requests.append((source, remote_service, frame[HEADER.size + length:]))
                        await socket.send(message(3, remote_service, call_id, encoding, reply))
            return handle

        async with serve(upstream(ROS, ROS_TOPIC, ROS_SERVICE, CDR, CDR_RESPONSE), LOOPBACK, 0, subprotocols=[PROTOCOL]) as ros:
            async with serve(upstream(MAV, MAV_TOPIC, MAV_SERVICE, JSON, JSON_RESPONSE), LOOPBACK, 0, subprotocols=[PROTOCOL]) as mav:
                sources = {ROS: URL.format(ros.sockets[0].getsockname()[1]), MAV: URL.format(mav.sockets[0].getsockname()[1])}
                async with await start_server(sources, 0) as bridge:
                    async with connect(URL.format(bridge.sockets[0].getsockname()[1]), subprotocols=[LEGACY_PROTOCOL], proxy=None) as ws:
                        async with asyncio.timeout(WAIT_S):
                            channels, services = {}, {}
                            while len(channels) < 2 or len(services) < 2:
                                item = json.loads(await ws.recv())
                                for channel in item.get("channels", []):
                                    channels[channel["topic"]] = channel["id"]
                                for srv in item.get("services", []):
                                    services[srv["name"]] = srv["id"]
                            for index, (topic, name, encoding, payload, reply) in enumerate(((ROS_TOPIC, ROS_SERVICE, CDR, CDR_PAYLOAD, CDR_RESPONSE),
                                                                                           (MAV_TOPIC, MAV_SERVICE, JSON, JSON_PAYLOAD, JSON_RESPONSE))):
                                await ws.send(event("subscribe", subscriptions=[{"id": CLIENT_SUB + index, "channelId": channels[topic]}]))
                                self.assertEqual(await ws.recv(), DATA_HEADER.pack(1, CLIENT_SUB + index, TIMESTAMP) + reply)
                                await ws.send(message(2, services[name], CLIENT_CALL + index, encoding, payload))
                                self.assertEqual(await ws.recv(), message(3, services[name], CLIENT_CALL + index, encoding, reply))
        self.assertEqual(requests, [(ROS, REMOTE_ID, CDR_PAYLOAD), (MAV, REMOTE_ID, JSON_PAYLOAD)])
