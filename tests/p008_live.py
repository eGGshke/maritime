"""Наблюдение P008 в штатном мосте: сцена Gazebo и явный replay тестовых данных."""

import json
import math
import subprocess
import sys
import time
import uuid
from pathlib import Path

import foxglove

from bridge import SIM_TIME_FIELD, STATUS_FIELD
from bridge.recording.session import record_event
from bridge.simulation import FRESH_FIELD
from bridge.visualization.schema import display_schema


ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "tests/fixtures/p008"
GENERATED = FIXTURE / "generated"
ENCODER_FILE = FIXTURE / "rudder_encoder.json"
RADAR_FILE = FIXTURE / "radar_scenario.json"
SCENE_COMMAND = (sys.executable, "-B", "-m", "tests.p008_scene")
RUN_PREFIX = "p008_live_"
SCENE_FILE = "scene_links.json"
SCENE_LOG = "scene.log"
PUBLISH_INTERVAL_S = 0.5
ENCODER_STEP_S = 1.0
RADAR_PHASE_S = 5.0
STOP_TIMEOUT_S = 2.0

MODULES_TOPIC = "/p008/modules/state"
RUDDER_TOPIC = "/p008/rudder/encoder"
RADAR_TOPIC = "/p008/radar/scan"
SOURCE = "source"
SYNTHETIC = "synthetic_fixture"
GAZEBO_SCENE = "gazebo_scene"
REASON = "reason"
WAITING, OBSERVED, UNAVAILABLE = "waiting", "observed", "unavailable"
SCENE_ERROR = "Не удалось прочитать сцену Gazebo; подробности: {}"
RUDDER_LINK, RADAR_LINK, PNP_LINK = "rudder_shaft_link", "radar_link", "pnp_link"
LINK_NAMES = (RUDDER_LINK, RADAR_LINK, PNP_LINK)
MOUNT_PRESENT = "mount_present"
COUNTS = "counts"
COUNTS_PER_REVOLUTION = "counts_per_revolution"
ZERO_COUNT = "zero_count"
COUNT = "count"
TURNS = "shaft_turns"
FRAME = "frame_id"
TARGETS = "targets"
TARGET_COUNT = "target_count"
NAME = "name"
POSITION = "position_m"
RANGE, AZIMUTH = "range_m", "azimuth_deg"

NUMBER = {"type": "number"}
INTEGER = {"type": "integer"}
STRING = {"type": "string"}
UNKNOWN_BOOL = {"type": ["boolean", "null"]}
BASE_FIELDS = {SOURCE: STRING, SIM_TIME_FIELD: {"type": ["number", "null"]}}
MODULES_SCHEMA = {"title": "P008Modules", "type": "object", "properties": {
    **BASE_FIELDS, STATUS_FIELD: STRING, REASON: {"type": ["string", "null"]},
    **{name: UNKNOWN_BOOL for name in LINK_NAMES},
}}
RUDDER_SCHEMA = {"title": "P008SyntheticEncoder", "type": "object", "properties": {
    **BASE_FIELDS, MOUNT_PRESENT: UNKNOWN_BOOL, COUNT: INTEGER, TURNS: NUMBER,
    COUNTS_PER_REVOLUTION: INTEGER, ZERO_COUNT: INTEGER,
}}
RADAR_SCHEMA = {"title": "P008SyntheticRadar", "type": "object", "properties": {
    **BASE_FIELDS, MOUNT_PRESENT: UNKNOWN_BOOL, FRAME: STRING, TARGET_COUNT: INTEGER,
    TARGETS: {"type": "array", "items": {"type": "object", "properties": {
        NAME: STRING, POSITION: {"type": "array", "items": NUMBER}, RANGE: NUMBER, AZIMUTH: NUMBER,
    }}},
}}


def encoder_sample(fixture, elapsed):
    counts = fixture[COUNTS]
    # Цикл туда и обратно без искусственного скачка с одного упора на другой.
    cycle = counts + counts[-2:0:-1]
    count = cycle[int(elapsed / ENCODER_STEP_S) % len(cycle)]
    resolution, zero = fixture[COUNTS_PER_REVOLUTION], fixture[ZERO_COUNT]
    return {COUNT: count, TURNS: (count - zero) / resolution,
            COUNTS_PER_REVOLUTION: resolution, ZERO_COUNT: zero}


def radar_sample(fixture, elapsed):
    targets = []
    if int(elapsed / RADAR_PHASE_S) % 2 == 0:
        for target in fixture[TARGETS]:
            x, y, z = target[POSITION]
            targets.append({**target, RANGE: math.hypot(x, y, z), AZIMUTH: math.degrees(math.atan2(y, x))})
    return {FRAME: fixture[FRAME], TARGET_COUNT: len(targets), TARGETS: targets}


def module_presence(links):
    return {name: None if links is None else name in links for name in LINK_NAMES}


class P008Telemetry:
    def __init__(self):
        self.encoder = json.loads(ENCODER_FILE.read_text())
        self.radar = json.loads(RADAR_FILE.read_text())
        self.channels = {topic: foxglove.Channel(topic, schema=display_schema(schema)) for topic, schema in (
            (MODULES_TOPIC, MODULES_SCHEMA), (RUDDER_TOPIC, RUDDER_SCHEMA), (RADAR_TOPIC, RADAR_SCHEMA))}
        self.links, self.reason = None, None
        self.status = WAITING
        self.origin, self.last_sim_time = None, None
        self.next_publish = 0.0
        directory = GENERATED / (RUN_PREFIX + uuid.uuid4().hex)
        directory.mkdir(parents=True)
        self.scene_file, self.scene_log = directory / SCENE_FILE, directory / SCENE_LOG
        # Нативный запрос выполняется другим процессом, не задерживая цикл моста.
        with self.scene_log.open("wb") as log:
            self.scene_process = subprocess.Popen((*SCENE_COMMAND, str(self.scene_file)), cwd=ROOT, stdout=log,
                                                  stderr=subprocess.STDOUT)

    def poll_scene(self):
        if self.status != WAITING or self.scene_process.poll() is None:
            return
        try:
            data = json.loads(self.scene_file.read_text()) if self.scene_process.returncode == 0 else None
            self.links = set(data) if isinstance(data, list) and all(isinstance(name, str) for name in data) else None
        except (OSError, ValueError, TypeError):
            self.links = None
        self.status = OBSERVED if self.links is not None else UNAVAILABLE
        if self.links is None:
            self.reason = SCENE_ERROR.format(self.scene_log)

    def emit(self, topic, data):
        self.channels[topic].log(data)
        record_event(topic, data)

    def publish(self, snapshot):
        now = time.monotonic()
        if now < self.next_publish:
            return
        self.next_publish = now + PUBLISH_INTERVAL_S
        self.poll_scene()
        sim_s = snapshot.get(SIM_TIME_FIELD) if snapshot.get(FRESH_FIELD) is True else None
        presence = module_presence(self.links)
        self.emit(MODULES_TOPIC, {SOURCE: GAZEBO_SCENE, STATUS_FIELD: self.status, REASON: self.reason,
                                 SIM_TIME_FIELD: sim_s, **presence})
        if sim_s is None or not math.isfinite(sim_s):
            return
        if self.origin is None or (self.last_sim_time is not None and sim_s < self.last_sim_time):
            self.origin = sim_s
        self.last_sim_time = sim_s
        elapsed = sim_s - self.origin
        self.emit(RUDDER_TOPIC, {SOURCE: SYNTHETIC, SIM_TIME_FIELD: sim_s, MOUNT_PRESENT: presence[RUDDER_LINK],
                               **encoder_sample(self.encoder, elapsed)})
        self.emit(RADAR_TOPIC, {SOURCE: SYNTHETIC, SIM_TIME_FIELD: sim_s, MOUNT_PRESENT: presence[RADAR_LINK],
                              **radar_sample(self.radar, elapsed)})

    def close(self):
        if self.scene_process.poll() is not None:
            return
        try:
            self.scene_process.terminate()
        except ProcessLookupError:
            pass
        try:
            self.scene_process.wait(timeout=STOP_TIMEOUT_S)
        except subprocess.TimeoutExpired:
            self.scene_process.kill()
            self.scene_process.wait()
