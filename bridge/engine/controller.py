from dataclasses import dataclass, field
from enum import Enum, auto
from threading import Event, Lock, Thread
from time import monotonic, monotonic_ns

from bridge.engine import (
    ACCEPTED, BUSY, ENGINES, INVALID, REJECTED,
    STALE, START, STOP, UNKNOWN, HEARTBEAT_INTERVAL_S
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
    owner: int | None = None
    phase: Phase = Phase.IDLE
    requested_changed_ns: int = field(default_factory=monotonic_ns)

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
        self._clients = set()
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

    def subscribe(self, client_id):
        with self._lock:
            self._clients.add(client_id)

    def unsubscribe(self, client_id):
        with self._lock:
            self._clients.discard(client_id)

            for session in self._engines.values():
                if session.owner == client_id:
                    self._revoke(session)

    def start_workers(self):
        for worker in self._workers:
            worker.start()

    def tick(self, engine):
        with self._lock:
            session = self._engines[engine]

            if session.phase in (Phase.STARTING, Phase.ACTIVE):
                if session.owner not in self._clients or self._start_denial() is not None:
                    self._revoke(session)

            if session.phase is Phase.ACTIVE:
                if self._transport.heartbeat(engine):
                    return

                self._revoke(session)

        self.flush_stop(engine)

    def close(self):
        with self._lock:
            self._shutdown.set()
            self._clients.clear()

            for session in self._engines.values():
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
            return self._start(client_id, engine)

        if action == STOP:
            return self._stop(engine)

        return INVALID

    @staticmethod
    def _revoke(session):
        session.owner = None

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

    def _start(self, client_id, engine):
        if self._shutdown.is_set() or client_id not in self._clients:
            return REJECTED

        with self._lock:
            if client_id not in self._clients:
                return REJECTED

            denial = self._start_denial()

            if denial is not None:
                return denial

            session = self._engines[engine]

            if session.phase is Phase.ACTIVE and session.owner == client_id:
                return ACCEPTED

            if session.phase is not Phase.IDLE:
                return BUSY

            session.owner = client_id
            session.set_phase(Phase.STARTING)

        result = self._transport.start(engine)

        with self._lock:
            if session.phase is Phase.CANCELLED_START or self._start_denial() is not None:
                session.owner = None
                session.set_phase(Phase.STOP_PENDING)
                return UNKNOWN if result == UNKNOWN else REJECTED

            if result == ACCEPTED:
                session.set_phase(Phase.ACTIVE)
            else:
                session.owner = None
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

            session.owner = None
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
            session.set_phase(Phase.IDLE if result == ACCEPTED else Phase.STOP_PENDING)

        return result
