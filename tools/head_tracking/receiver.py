from dataclasses import dataclass
from ipaddress import IPv4Address
from math import isfinite
import os
import socket
import struct
from threading import Event, Lock, Thread
from time import monotonic

from . import (
    ANGLE_LIMIT, DEAD_ZONE_DEG, DEAD_ZONE_BLEND_DEG, ENV_DEAD_ZONE, ENV_DEAD_ZONE_BLEND, ENV_HOST, ENV_HZ,
    ENV_PITCH_GAIN, ENV_PITCH_AXIS, ENV_PITCH_DEAD_ZONE, ENV_PORT, ENV_SMOOTHING, PITCH, ROLL,
    ENV_SOURCE, ENV_TIMEOUT, ENV_YAW_GAIN, MAX_HZ, MSG_INVALID_CONFIG, PACKET_FORMAT, PACKET_SIZE, PITCH_GAIN,
    ENV_MIN_DELTA, MAX_DEAD_ZONE_BLEND_DEG, MAX_GAIN, MAX_SMOOTHING_S, MIN_PORT, MAX_PORT, MIN_DELTA_DEG,
    MAX_MIN_DELTA_DEG, NATIVE_SCALE,
    MS_PER_S, RECEIVE_TIMEOUT_S, RECEIVER_JOIN_S,
    SMOOTHING_S, TIMEOUT_MS, UDP_HOST, UDP_PORT, UDP_SOURCE, YAW_GAIN,
    AUTO_RECONNECT, BOOL_VALUES, ENV_AUTO_RECONNECT, ENV_RECONNECT_INTERVAL, ENV_STATE_INTERVAL,
    RECONNECT_INTERVAL_S, RECONNECT_INTERVAL_RANGE, STATE_INTERVAL_S, STATE_INTERVAL_RANGE,
)


@dataclass(frozen=True)
class Config:
    host: str = UDP_HOST
    source: str = UDP_SOURCE
    port: int = UDP_PORT
    dead_zone: float = DEAD_ZONE_DEG
    yaw_gain: float = YAW_GAIN
    pitch_gain: float = PITCH_GAIN
    max_hz: float = MAX_HZ
    timeout_ms: int = TIMEOUT_MS
    smoothing: float = SMOOTHING_S
    min_delta_deg: float = MIN_DELTA_DEG
    dead_zone_blend: float = DEAD_ZONE_BLEND_DEG
    pitch_axis: str = PITCH
    pitch_dead_zone: float | None = None
    state_interval_s: float = STATE_INTERVAL_S
    reconnect_interval_s: float = RECONNECT_INTERVAL_S
    auto_reconnect: bool = AUTO_RECONNECT

    def __post_init__(self):
        try:
            IPv4Address(self.host)
            source = IPv4Address(self.source)
            if (source.is_unspecified or source.is_multicast or source == IPv4Address(0xffffffff)
                    or not MIN_PORT <= self.port <= MAX_PORT or not 1 <= self.timeout_ms <= TIMEOUT_MS
                    or not 0 < self.max_hz <= MAX_HZ or not 0 <= self.dead_zone <= ANGLE_LIMIT
                    or not 0 < abs(self.yaw_gain) <= MAX_GAIN or not 0 < abs(self.pitch_gain) <= MAX_GAIN
                    or not 0 <= self.smoothing <= MAX_SMOOTHING_S
                    or not MIN_DELTA_DEG <= self.min_delta_deg <= MAX_MIN_DELTA_DEG
                    or not 0 <= self.dead_zone_blend <= MAX_DEAD_ZONE_BLEND_DEG
                    or self.pitch_axis not in (PITCH, ROLL)
                    or self.pitch_dead_zone is not None and not 0 <= self.pitch_dead_zone <= ANGLE_LIMIT
                    or not STATE_INTERVAL_RANGE[0] <= self.state_interval_s <= STATE_INTERVAL_RANGE[1]
                    or not RECONNECT_INTERVAL_RANGE[0] <= self.reconnect_interval_s <= RECONNECT_INTERVAL_RANGE[1]
                    or type(self.auto_reconnect) is not bool):
                raise ValueError()
        except ValueError:
            raise ValueError(MSG_INVALID_CONFIG) from None

    @classmethod
    def from_env(cls, env=None):
        env = os.environ if env is None else env
        try:
            reconnect = env.get(ENV_AUTO_RECONNECT, BOOL_VALUES[int(AUTO_RECONNECT)])
            if reconnect not in BOOL_VALUES:
                raise ValueError()
            return cls(env.get(ENV_HOST, UDP_HOST), env.get(ENV_SOURCE, UDP_SOURCE), int(env.get(ENV_PORT, UDP_PORT)),
                       float(env.get(ENV_DEAD_ZONE, DEAD_ZONE_DEG)), float(env.get(ENV_YAW_GAIN, YAW_GAIN)),
                       float(env.get(ENV_PITCH_GAIN, PITCH_GAIN)), float(env.get(ENV_HZ, MAX_HZ)),
                       int(env.get(ENV_TIMEOUT, TIMEOUT_MS)), float(env.get(ENV_SMOOTHING, SMOOTHING_S)),
                       float(env.get(ENV_MIN_DELTA, MIN_DELTA_DEG)), float(env.get(ENV_DEAD_ZONE_BLEND, DEAD_ZONE_BLEND_DEG)),
                       env.get(ENV_PITCH_AXIS, PITCH),
                       float(env[ENV_PITCH_DEAD_ZONE]) if env.get(ENV_PITCH_DEAD_ZONE) else None,
                       float(env.get(ENV_STATE_INTERVAL, STATE_INTERVAL_S)),
                       float(env.get(ENV_RECONNECT_INTERVAL, RECONNECT_INTERVAL_S)), reconnect == BOOL_VALUES[1])
        except ValueError:
            raise ValueError(MSG_INVALID_CONFIG) from None

    @property
    def timeout(self):
        return self.timeout_ms / MS_PER_S

    @property
    def min_delta(self):
        return self.min_delta_deg * NATIVE_SCALE


@dataclass(frozen=True)
class Orientation:
    yaw: float
    pitch: float
    roll: float
    received_at: float


class Latest:
    """Один слот; отвергнутые пакеты не продлевают свежесть."""
    def __init__(self, source, clock=monotonic):
        self.source, self.clock = source, clock
        self.lock = Lock()
        self.latest = None
        self.accepted = self.rejected = 0
        self.max_gap = 0.0
        self.first_at = None

    def receive(self, data, source):
        values = struct.unpack(PACKET_FORMAT, data) if len(data) == PACKET_SIZE else ()
        with self.lock:
            if source != self.source or not values or not all(isfinite(x) for x in values):
                self.rejected += 1
                return False
            now = self.clock()
            if self.first_at is None:
                self.first_at = now
            if self.latest is not None:
                self.max_gap = max(self.max_gap, now - self.latest.received_at)
            self.latest = Orientation(*values[3:], now)
            self.accepted += 1
            return True

    def snapshot(self):
        with self.lock:
            return self.latest, self.accepted, self.rejected

    def gap(self):
        with self.lock:
            return self.max_gap

    def continuous(self, start, timeout):
        with self.lock:
            return (self.latest is not None and self.first_at - start <= timeout and self.max_gap < timeout
                    and self.clock() - self.latest.received_at < timeout)

    def fresh(self, timeout):
        packet, _, _ = self.snapshot()
        return packet if packet is not None and 0 <= self.clock() - packet.received_at < timeout else None


class Receiver:
    def __init__(self, config, latest):
        self.latest = latest
        self.socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            self.socket.bind((config.host, config.port))
            self.socket.settimeout(RECEIVE_TIMEOUT_S)
        except OSError:
            self.socket.close()
            raise
        self.closed = Event()
        self.thread = Thread(target=self._run, daemon=True)

    def start(self):
        self.thread.start()

    def _run(self):
        while not self.closed.is_set():
            try:
                data, peer = self.socket.recvfrom(PACKET_SIZE + 1)
                self.latest.receive(data, peer[0])
            except socket.timeout:
                continue
            except OSError:
                break

    def close(self):
        self.closed.set()
        self.thread.join(RECEIVER_JOIN_S)
        self.socket.close()
