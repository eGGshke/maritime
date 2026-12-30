from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from ipaddress import IPv4Address
from math import isfinite
import os
from threading import Event
from urllib.parse import quote

from . import (
    ANGLE_STEP_RANGE, CONFIRM_POLL_RANGE, CONFIRM_POLL_S, CONFIRM_SAMPLES, CONFIRM_SAMPLES_RANGE,
    CONFIRM_TIMEOUT_RANGE, CONFIRM_TIMEOUT_S, EMPTY, ENV_CONFIRM_SAMPLES, ENV_CONFIRM_TIMEOUT, ENV_IDLE_POLL,
    ENV_IP, ENV_MANUAL_CONFIRM_POLL, ENV_MANUAL_PAN_STEP, ENV_MANUAL_TILT_STEP, ENV_MANUAL_ZOOM_STEP,
    ENV_PASSWORD, ENV_TRACK_CONFIRM_POLL, ENV_TRACK_PAN_STEP, ENV_TRACK_TILT_STEP, ENV_USER, HTTP_URL,
    IDLE_POLL_RANGE, MSG_CONFIRM_CONFIG, MSG_MOTION_CONFIG, NATIVE_SCALE, POLL_S, RTSP_URL, STEP,
    TRACK_CONFIRM_POLL_S, TRACK_STEP, ZOOM_STEP_RANGE,
)


@dataclass(frozen=True)
class CameraConfig:
    ip: str
    user: str = field(repr=False)
    password: str = field(repr=False)

    @classmethod
    def from_env(cls, env=None):
        env = os.environ if env is None else env
        ip, user, password = (env.get(key, EMPTY) for key in (ENV_IP, ENV_USER, ENV_PASSWORD))
        if not (ip and user and password):
            return None
        try:
            return cls(str(IPv4Address(ip)), user, password)
        except ValueError:
            return None

    def http_url(self, endpoint):
        return HTTP_URL.format(self.ip, endpoint)

    def rtsp_url(self):
        return RTSP_URL.format(quote(self.user, safe=EMPTY), quote(self.password, safe=EMPTY), self.ip)


def read_number(env, key, default, limits, convert=float):
    try:
        value = convert(env.get(key, default))
        if isfinite(value) and limits[0] <= value <= limits[1]:
            return value
    except (ValueError, TypeError, OverflowError):
        pass
    raise ValueError(MSG_MOTION_CONFIG.format(key))


def read_step(env, key, default, limits):
    try:
        value = Decimal(str(env.get(key, default / NATIVE_SCALE)))
        if value.is_finite() and Decimal(str(limits[0])) <= value <= Decimal(str(limits[1])):
            native = value * NATIVE_SCALE
            if native == native.to_integral_value():
                return int(native)
    except (InvalidOperation, ValueError, TypeError):
        pass
    raise ValueError(MSG_MOTION_CONFIG.format(key))


@dataclass(frozen=True)
class MotionConfig:
    manual_step: tuple[int, int, int] = STEP
    tracking_step: tuple[int, int, int] = TRACK_STEP
    idle_poll_s: float = POLL_S
    manual_confirm_poll_s: float = CONFIRM_POLL_S
    tracking_confirm_poll_s: float = TRACK_CONFIRM_POLL_S
    confirm_timeout_s: float = CONFIRM_TIMEOUT_S
    confirm_samples: int = CONFIRM_SAMPLES

    @classmethod
    def from_env(cls, env=None):
        env = os.environ if env is None else env
        config = cls(
            manual_step=(read_step(env, ENV_MANUAL_PAN_STEP, STEP[0], ANGLE_STEP_RANGE),
                         read_step(env, ENV_MANUAL_TILT_STEP, STEP[1], ANGLE_STEP_RANGE),
                         read_step(env, ENV_MANUAL_ZOOM_STEP, STEP[2], ZOOM_STEP_RANGE)),
            tracking_step=(read_step(env, ENV_TRACK_PAN_STEP, TRACK_STEP[0], ANGLE_STEP_RANGE),
                           read_step(env, ENV_TRACK_TILT_STEP, TRACK_STEP[1], ANGLE_STEP_RANGE), 0),
            idle_poll_s=read_number(env, ENV_IDLE_POLL, POLL_S, IDLE_POLL_RANGE),
            manual_confirm_poll_s=read_number(env, ENV_MANUAL_CONFIRM_POLL, CONFIRM_POLL_S, CONFIRM_POLL_RANGE),
            tracking_confirm_poll_s=read_number(env, ENV_TRACK_CONFIRM_POLL, TRACK_CONFIRM_POLL_S, CONFIRM_POLL_RANGE),
            confirm_timeout_s=read_number(env, ENV_CONFIRM_TIMEOUT, CONFIRM_TIMEOUT_S, CONFIRM_TIMEOUT_RANGE),
            confirm_samples=read_number(env, ENV_CONFIRM_SAMPLES, CONFIRM_SAMPLES, CONFIRM_SAMPLES_RANGE, int),
        )
        if config.confirm_timeout_s <= (config.confirm_samples - 1) * max(config.manual_confirm_poll_s,
                                                                           config.tracking_confirm_poll_s):
            raise ValueError(MSG_CONFIRM_CONFIG)
        return config


class AuthGate:
    """Окончательный отказ одного протокола блокирует новые попытки обоих."""

    def __init__(self):
        self.blocked = Event()

    def deny(self):
        self.blocked.set()
