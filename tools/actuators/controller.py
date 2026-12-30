"""Удержание по токену, независимый watchdog и приоритет нейтрали."""

from collections import OrderedDict
from dataclasses import dataclass, field
from os import environ

from . import (
    ACCEPTED, BUSY, CENTER, CENTER_REQUESTED, CENTER_RETRY_S, DEFAULT_CHANNELS, DEFAULT_LEASE_MS,
    DEFAULT_MAX, DEFAULT_MIN, DEFAULT_PWM, DISABLED, ENV_CHANNEL, ENV_ENABLE, ENV_LEASE, ENV_MAX,
    ENV_MIN, ENV_PWM, EXPIRED, HOLD, INVALID, INVALID_CONFIG, LEASE_RANGE_MS, LEFT, MAX_CHANNEL,
    MAX_PWM, MAX_RETIRED, MAX_TOKEN_LENGTH, MS_PER_S, OFF, ON, RETIRED_TTL_S, RIGHT, UNAVAILABLE,
)


@dataclass(frozen=True)
class Output:
    channel: int
    left: int
    center: int
    right: int

    def pwm(self, direction):
        return {LEFT: self.left, CENTER: self.center, RIGHT: self.right}[direction]


@dataclass(frozen=True)
class Settings:
    enabled: bool
    outputs: dict
    lease_s: float

    @classmethod
    def load(cls, env=None):
        env = environ if env is None else env
        enable = env.get(ENV_ENABLE, OFF)
        minimum = int(env.get(ENV_MIN, DEFAULT_MIN))
        maximum = int(env.get(ENV_MAX, DEFAULT_MAX))
        lease = int(env.get(ENV_LEASE, DEFAULT_LEASE_MS))
        outputs = {}
        for name, channel in DEFAULT_CHANNELS.items():
            values = [int(env.get(ENV_PWM.format(name.upper(), direction.upper()), default))
                      for direction, default in zip((LEFT, CENTER, RIGHT), DEFAULT_PWM)]
            outputs[name] = Output(int(env.get(ENV_CHANNEL.format(name.upper()), channel)), *values)
        channels = {output.channel for output in outputs.values()}
        if (enable not in (ON, OFF) or not 0 < minimum < maximum <= MAX_PWM
                or not LEASE_RANGE_MS[0] <= lease <= LEASE_RANGE_MS[1]
                or len(channels) != len(outputs) or any(not 1 <= channel <= MAX_CHANNEL for channel in channels)
                or any(not (minimum <= min(output.left, output.right) < output.center
                            < max(output.left, output.right) <= maximum) for output in outputs.values())):
            raise ValueError(INVALID_CONFIG)
        return cls(enable == ON, outputs, lease / MS_PER_S)


@dataclass
class Axis:
    token: str | None = None
    direction: str = CENTER
    deadline: float = 0.0
    move_pending: bool = False
    center_pending: bool = False
    retry_at: float = 0.0
    retired: OrderedDict = field(default_factory=OrderedDict)

    def retire(self, token, now):
        self.retired.pop(token, None)
        self.retired[token] = now + RETIRED_TTL_S
        while len(self.retired) > MAX_RETIRED:
            self.retired.popitem(last=False)

    def release(self, now):
        if self.token is not None:
            self.retire(self.token, now)
            self.token = None
            self.direction = CENTER
            self.move_pending = False
            self.center_pending = True
            self.retry_at = now


@dataclass(frozen=True)
class Command:
    target: str
    direction: str
    channel: int
    pwm: int


class Controller:
    def __init__(self, settings):
        self.settings = settings
        self.axes = {name: Axis() for name in settings.outputs}
        self.inflight = None

    def expire(self, now):
        for axis in self.axes.values():
            while axis.retired and next(iter(axis.retired.values())) <= now:
                axis.retired.popitem(last=False)
            if axis.token is not None and now >= axis.deadline:
                axis.release(now)

    def request(self, target, token, action, now, available=True):
        self.expire(now)
        if not self.settings.enabled:
            return False, DISABLED
        axis = self.axes.get(target)
        if axis is None or not isinstance(token, str) or not 0 < len(token) <= MAX_TOKEN_LENGTH:
            return False, INVALID
        if action == CENTER:
            # Даже если отпускание пришло раньше нажатия, этот токен уже нельзя активировать.
            axis.retire(token, now)
            if axis.token == token:
                axis.release(now)
            return True, CENTER_REQUESTED
        if action == HOLD:
            if axis.token != token:
                return False, EXPIRED
            if not available:
                axis.release(now)
                return False, UNAVAILABLE
            axis.deadline = now + self.settings.lease_s
            return True, ACCEPTED
        if action not in (LEFT, RIGHT):
            return False, INVALID
        if token in axis.retired:
            return False, EXPIRED
        if axis.token is not None or any(item.center_pending for item in self.axes.values()):
            return False, BUSY
        if not available:
            return False, UNAVAILABLE
        axis.token = token
        axis.direction = action
        axis.deadline = now + self.settings.lease_s
        axis.move_pending = True
        return True, ACCEPTED

    def next_command(self, now, available=True):
        self.expire(now)
        if not available:
            self.stop(now)
            return None
        if self.inflight is not None:
            return None
        # MAVROS обрабатывает один CommandLong 183 за раз; нейтраль всегда важнее нового движения.
        centers = [(name, axis) for name, axis in self.axes.items() if axis.center_pending]
        for name, axis in centers:
            if now >= axis.retry_at:
                return self._command(name, CENTER)
        if centers:
            return None
        for name, axis in self.axes.items():
            if axis.move_pending:
                axis.move_pending = False
                return self._command(name, axis.direction)
        return None

    def _command(self, name, direction):
        output = self.settings.outputs[name]
        self.inflight = Command(name, direction, output.channel, output.pwm(direction))
        return self.inflight

    def complete(self, success, now):
        command = self.inflight
        self.inflight = None
        if command is None:
            return
        axis = self.axes[command.target]
        if command.direction == CENTER:
            axis.center_pending = not success
            axis.retry_at = now + CENTER_RETRY_S
        elif not success:
            axis.release(now)

    def stop(self, now):
        for axis in self.axes.values():
            axis.release(now)

    @property
    def idle(self):
        return self.inflight is None and not any(axis.token or axis.center_pending for axis in self.axes.values())
