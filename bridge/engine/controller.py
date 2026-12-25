from bridge.recording import (ENGINE_EVENTS_TOPIC, INTERNAL, SOURCE, SYSTEM, ENGINE, ACTION, REASON, SHUTDOWN, REASON_HEARTBEAT, REASON_WORLD_PAUSED, REASON_WORLD_STALE, COMMAND_ID, RESULT, REASON_START_UNKNOWN)
from uuid import uuid4
from bridge.recording.session import record_event
from dataclasses import dataclass, field
from enum import Enum, auto
from threading import Event, Lock, Thread
from time import monotonic, monotonic_ns

from bridge.engine import (
    ACCEPTED, BUSY, ENGINES, INVALID, REJECTED,
    STALE, START, STOP, UNKNOWN, HEARTBEAT_INTERVAL_S, RESULT_FIELD
)
from bridge.simulation import FRESH_FIELD, PAUSED_FIELD


class Phase(Enum):
    IDLE = auto()
    STARTING = auto()
    ACTIVE = auto()
    CANCELLED_START = auto()
    STOP_PENDING = auto()
    STOPPING = auto()


@dataclass
class EngineSession:
    phase: Phase = Phase.IDLE
    requested_changed_ns: int = field(default_factory=monotonic_ns)
    internal_stop_id: str | None = None

    @property
    def requested_running(self):
        return self.phase in (Phase.STARTING, Phase.ACTIVE)

    def set_phase(self, phase):
        previous = self.requested_running
        self.phase = phase

        if previous != self.requested_running:
            self.requested_changed_ns = monotonic_ns()


class EngineController:
    def __init__(self, transport, state):
        self._transport = transport
        self._state = state
        self._lock = Lock()
        self._engines = {
            engine: EngineSession() for engine in ENGINES
        }
        self._shutdown = Event()
        self._workers = tuple(
            Thread(target=self._run, args=(engine,))
            for engine in ENGINES
        )

    def requested_state(self, engine):
        with self._lock:
            session = self._engines[engine]
            return session.requested_running, session.requested_changed_ns

    def start_workers(self):
        for worker in self._workers:
            worker.start()

    def tick(self, engine):
        with self._lock:
            session = self._engines[engine]

            if session.phase in (Phase.STARTING, Phase.ACTIVE):
                denial = self._start_denial()
                if denial is not None:
                    self._record_stop(engine, REASON_WORLD_STALE if denial == STALE else REASON_WORLD_PAUSED)
                    self._revoke(session)

            if session.phase is Phase.ACTIVE:
                if self._transport.heartbeat(engine):
                    return

                self._record_stop(engine, REASON_HEARTBEAT)
                self._revoke(session)

        self.flush_stop(engine)

    def close(self):
        with self._lock:
            self._shutdown.set()

            for engine, session in self._engines.items():
                if session.requested_running:
                    self._record_stop(engine, SHUTDOWN)
                self._revoke(session)

        for worker in self._workers:
            if worker.ident is not None:
                worker.join()

        for engine in ENGINES:
            self.flush_stop(engine)

    def _run(self, engine):
        while not self._shutdown.is_set():
            started = monotonic()

            self.tick(engine)

            elapsed = monotonic() - started
            self._shutdown.wait(max(0, HEARTBEAT_INTERVAL_S - elapsed))

    def command(self, client_id, engine, action):
        if engine not in self._engines:
            return INVALID

        if action == START:
            return self._start(engine)

        if action == STOP:
            return self._stop(engine)

        return INVALID

    def _record_stop(self, engine, reason):
        session = self._engines[engine]
        if session.internal_stop_id is None:
            session.internal_stop_id = str(uuid4())
            record_event(ENGINE_EVENTS_TOPIC, {COMMAND_ID: session.internal_stop_id, SOURCE: SYSTEM,
                                               ENGINE: engine, ACTION: STOP, REASON: reason}, kind=INTERNAL)

    @staticmethod
    def _revoke(session):
        if session.phase is Phase.STARTING:
            session.set_phase(Phase.CANCELLED_START)
        elif session.phase is Phase.ACTIVE:
            session.set_phase(Phase.STOP_PENDING)

    def _start_denial(self):
        snapshot = self._state.snapshot()

        if not snapshot[FRESH_FIELD]:
            return STALE

        if snapshot.get(PAUSED_FIELD, True):
            return REJECTED

        return None

    def _start(self, engine):
        with self._lock:
            if self._shutdown.is_set():
                return REJECTED

            denial = self._start_denial()

            if denial is not None:
                return denial

            session = self._engines[engine]

            if session.phase is Phase.ACTIVE:
                return ACCEPTED

            if session.phase is not Phase.IDLE:
                return BUSY

            session.set_phase(Phase.STARTING)

        result = self._transport.start(engine)

        with self._lock:
            denial = self._start_denial()
            if session.phase is Phase.CANCELLED_START or self._shutdown.is_set() or denial is not None:
                if self._shutdown.is_set():
                    self._record_stop(engine, SHUTDOWN)
                elif denial is not None:
                    self._record_stop(engine, REASON_WORLD_STALE if denial == STALE else REASON_WORLD_PAUSED)
                session.set_phase(Phase.STOP_PENDING)
                return UNKNOWN if result == UNKNOWN else REJECTED

            if result == ACCEPTED:
                session.set_phase(Phase.ACTIVE)
            else:
                if result == UNKNOWN:
                    self._record_stop(engine, REASON_START_UNKNOWN)
                session.set_phase(Phase.STOP_PENDING if result == UNKNOWN else Phase.IDLE)

            return result

    def _stop(self, engine):
        with self._lock:
            session = self._engines[engine]

            if session.phase is Phase.STARTING:
                self._revoke(session)
                return ACCEPTED

            if session.phase in (Phase.CANCELLED_START, Phase.STOP_PENDING, Phase.STOPPING):
                return ACCEPTED

            session.set_phase(Phase.STOPPING)

        return self._send_stop(engine, session)

    def flush_stop(self, engine):
        with self._lock:
            session = self._engines[engine]

            if session.phase is not Phase.STOP_PENDING:
                return None

            session.set_phase(Phase.STOPPING)

        return self._send_stop(engine, session)

    def _send_stop(self, engine, session):
        result = self._transport.stop(engine)

        with self._lock:
            if session.internal_stop_id is not None:
                record_event(ENGINE_EVENTS_TOPIC, {COMMAND_ID: session.internal_stop_id, SOURCE: SYSTEM,
                                                   ENGINE: engine, ACTION: STOP, RESULT_FIELD: result}, kind=RESULT)
                if result == ACCEPTED:
                    session.internal_stop_id = None
            session.set_phase(Phase.IDLE if result == ACCEPTED else Phase.STOP_PENDING)

        return result
