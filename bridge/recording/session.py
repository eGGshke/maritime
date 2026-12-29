import hashlib
import logging
import os
import subprocess
from pathlib import Path
from queue import Full, Queue
from threading import Lock, Thread
from time import monotonic_ns
from uuid import uuid4
from xml.etree.ElementTree import ParseError, parse

import foxglove
from foxglove.mcap import MCAPWriteOptions

from bridge import SIM_TIME_FIELD
from bridge.visualization.schema import display_schema
from bridge.config import WAMV_MODEL_PATH, WORLD_CONFIG_PATH, WORLD_ENV
from bridge.recording import (
    CODE_CONTENT_HASH, SOURCE_FILES, CODE_HASH, COMPLETE, DEFAULT_SCENARIO, DEFAULT_VARIANT, DIRECT, DISABLED_VALUE, DROPPED,
    ENABLED, END, ENVIRONMENT, EPISODE_ID, EXIT_TIMEOUT, FILE, FORMAT, FORMAT_VERSION, GIT_REV_CMD,
    JOURNAL_SCHEMA, JOURNAL_TOPIC, KIND, METADATA, MODEL_HASH, NO_SOURCE_TIME, NOISE, OPERATOR,
    OWNER, PAYLOAD, PHYSICS_STEP_PATH, QUEUE_CAPACITY, REASON, RECORD_DIR_ENV, RECORD_DISABLE_ENV,
    RECORD_ERROR, RECORD_FILENAME, RECORD_ROOT, RECORDING_STATE_TOPIC, RECV_NS, SAMPLE,
    SCENARIO_ENV, SCENARIO_ID, SEED, SEQ, SESSION_ID, SHUTDOWN, START, START_POSE, STEP_S,
    TIME_UNKNOWN, TOPIC, TRANSPORT, UNAVAILABLE, VARIANT, VARIANT_ENV, WORLD_HASH,
    WORLD_POSE_PATH, MODEL_POSE_PATH, REVISION_ENV, WORLD_RESET,
)

_active = None


def code_revision():
    if os.environ.get(REVISION_ENV):
        return os.environ[REVISION_ENV]
    try:
        return subprocess.check_output(GIT_REV_CMD, cwd=RECORD_ROOT.parents[1], text=True,
                                       stderr=subprocess.DEVNULL, timeout=2).strip()
    except (OSError, subprocess.SubprocessError):
        return UNAVAILABLE


def metadata():
    try:
        world = Path(os.environ.get(WORLD_ENV, WORLD_CONFIG_PATH))
        tree = parse(world)
        revision = code_revision()
        root = RECORD_ROOT.parents[1]
        digest = hashlib.sha256()
        for pattern in SOURCE_FILES:
            for path in sorted(root.glob(pattern)):
                if path.is_file():
                    digest.update(str(path.relative_to(root)).encode())
                    digest.update(path.read_bytes())
        return {CODE_HASH: revision, CODE_CONTENT_HASH: digest.hexdigest(), WORLD_HASH: hashlib.sha256(world.read_bytes()).hexdigest(),
                MODEL_HASH: hashlib.sha256(WAMV_MODEL_PATH.read_bytes()).hexdigest(),
                STEP_S: float(tree.findtext(PHYSICS_STEP_PATH)),
                START_POSE: tree.findtext(WORLD_POSE_PATH) or tree.findtext(MODEL_POSE_PATH),
                TRANSPORT: DIRECT, OWNER: OPERATOR,
                SEED: None, NOISE: UNAVAILABLE, SCENARIO_ID: os.environ.get(SCENARIO_ENV, DEFAULT_SCENARIO),
                VARIANT: os.environ.get(VARIANT_ENV, DEFAULT_VARIANT)}
    except (OSError, ValueError, TypeError, ParseError, subprocess.SubprocessError):
        return {CODE_HASH: UNAVAILABLE, WORLD_HASH: UNAVAILABLE, MODEL_HASH: UNAVAILABLE,
                SCENARIO_ID: os.environ.get(SCENARIO_ENV, DEFAULT_SCENARIO),
                VARIANT: os.environ.get(VARIANT_ENV, DEFAULT_VARIANT), TRANSPORT: DIRECT,
                OWNER: OPERATOR, SEED: None, NOISE: UNAVAILABLE}


class RecordingSession:
    def __init__(self, session_id, *, directory=None, clock=monotonic_ns):
        self._session = session_id
        self._clock = clock
        self._start = clock()
        self._lock = Lock()
        self._seq = 0
        self._episode = str(uuid4())
        self._last_world_time = None
        self._queue = Queue(maxsize=QUEUE_CAPACITY)
        self._dropped = 0
        self._error = None
        self._closed = False
        self.metadata = metadata()
        folder = Path(directory or os.environ.get(RECORD_DIR_ENV, RECORD_ROOT))
        folder.mkdir(parents=True, exist_ok=True)
        self.path = folder / RECORD_FILENAME.format(session_id)
        # Unchunked MCAP permits an independent standard-library validator without extra dependencies.
        self._writer = foxglove.open_mcap(self.path, writer_options=MCAPWriteOptions(
            compression=None, use_chunks=False, emit_chunk_indexes=False, emit_message_indexes=False))
        self._journal = foxglove.Channel(JOURNAL_TOPIC, schema=display_schema(JOURNAL_SCHEMA))
        self._worker = Thread(target=self._write, daemon=True)
        self._worker.start()
        self.record(JOURNAL_TOPIC, {METADATA: self.metadata}, kind=START)

    def _enqueue(self, topic, payload, kind, sim_s):
        self._seq += 1
        event = {FORMAT: FORMAT_VERSION, SESSION_ID: self._session, EPISODE_ID: self._episode,
                 SEQ: self._seq, RECV_NS: self._clock() - self._start, SIM_TIME_FIELD: sim_s,
                 TIME_UNKNOWN: NO_SOURCE_TIME if sim_s is None else None, KIND: kind, TOPIC: topic,
                 PAYLOAD: dict(payload)}
        try:
            self._queue.put_nowait(event)
        except Full:
            self._dropped += 1

    def record(self, topic, payload, *, kind=SAMPLE):
        sim_s = payload.get(SIM_TIME_FIELD)
        with self._lock:
            if not self._closed:
                self._enqueue(topic, payload, kind, sim_s)

    def world(self, payload):
        sim_s = payload.get(SIM_TIME_FIELD)
        with self._lock:
            if self._closed:
                return
            if sim_s is not None and self._last_world_time is not None and sim_s < self._last_world_time:
                self._enqueue(JOURNAL_TOPIC, {REASON: WORLD_RESET, COMPLETE: self._dropped == 0},
                              END, self._last_world_time)
                self._episode = str(uuid4())
                self._enqueue(JOURNAL_TOPIC, {METADATA: self.metadata}, START, sim_s)
            if sim_s is not None:
                self._last_world_time = sim_s

    def _write(self):
        while True:
            event = self._queue.get()
            if event is None:
                return
            try:
                self._journal.log(event)
            except Exception:
                self._error = RECORD_ERROR
                logging.getLogger(__name__).exception(RECORD_ERROR)

    def state(self):
        return {ENABLED: self._error is None, FILE: str(self.path), DROPPED: self._dropped,
                REASON: self._error, SESSION_ID: self._session}

    def close(self):
        with self._lock:
            if self._closed:
                return
            self._enqueue(JOURNAL_TOPIC, {REASON: SHUTDOWN,
                                         COMPLETE: self._dropped == 0 and self._error is None},
                          END, self._last_world_time)
            self._closed = True
        try:
            self._queue.put(None, timeout=EXIT_TIMEOUT)
            self._worker.join(EXIT_TIMEOUT)
            if self._worker.is_alive():
                self._error = RECORD_ERROR
            self._writer.close()
        except Exception:
            logging.getLogger(__name__).exception(RECORD_ERROR)


def start_recording(session_id, **kwargs):
    global _active
    _active = None
    if os.environ.get(RECORD_DISABLE_ENV) == DISABLED_VALUE:
        return None
    try:
        _active = RecordingSession(session_id, **kwargs)
        return _active
    except Exception:
        logging.getLogger(__name__).exception(RECORD_ERROR)
        return None


def record_event(topic, payload, *, kind=SAMPLE):
    if _active is not None:
        _active.record(topic, payload, kind=kind)


def emit(topic, payload):
    foxglove.log(topic, payload)
    record_event(topic, payload)
