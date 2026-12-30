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
    ABSOLUTE, CONTINUOUS, ENV_PTZ_MODE, ENV_MOMENTARY_VERIFIED, ENV_PAN_MAX_SPEED, ENV_TILT_MAX_SPEED,
    ENV_ACCELERATION, ENV_DECELERATION, ENV_POSITION_KP, ENV_CONTROL_HZ, ENV_PULSE_MS, ENV_POSITION_TOLERANCE,
    ENV_PAN_DIRECTION, ENV_TILT_DIRECTION, ENV_MIN_SPEED, MAX_PULSE_MS, MIN_PULSE_MS, MS_PER_S,
    MSG_VELOCITY_CONFIG, POSITIVE_DIRECTION, NEGATIVE_DIRECTION, VERIFIED_VALUES, VELOCITY_SPEED,
    VELOCITY_MIN_SPEED, VELOCITY_ACCELERATION, VELOCITY_DECELERATION, VELOCITY_KP, VELOCITY_HZ,
    VELOCITY_PULSE_MS, VELOCITY_TOLERANCE_DEG, VELOCITY_SPEED_RANGE, VELOCITY_RAMP_RANGE, VELOCITY_KP_RANGE,
    VELOCITY_HZ_RANGE, VELOCITY_TOLERANCE_RANGE,
    ENV_REVERSAL_SETTLE, ENV_REVERSAL_TIMEOUT, ENV_DIRECTION_GRACE, ENV_DIRECTION_TOLERANCE,
    ENV_PTZ_RECONNECT_INTERVAL, REVERSAL_SETTLE_S, REVERSAL_TIMEOUT_S, DIRECTION_GRACE_S, DIRECTION_TOLERANCE_DEG,
    REVERSAL_SETTLE_RANGE, REVERSAL_TIMEOUT_RANGE, DIRECTION_GRACE_RANGE, DIRECTION_TOLERANCE_RANGE,
    PTZ_RECONNECT_INTERVAL_S, PTZ_RECONNECT_INTERVAL_RANGE,
    ENV_PTZ_CONNECT_TIMEOUT, ENV_PTZ_READ_TIMEOUT, PTZ_HTTP_TIMEOUT_S, PTZ_HTTP_TIMEOUT_RANGE,
    ENV_BRAKE_ZONE, BRAKE_ZONE_DEG, BRAKE_ZONE_RANGE,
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


def read_choice(env, key, default, choices):
    value = env.get(key, default)
    if value not in choices:
        raise ValueError(MSG_MOTION_CONFIG.format(key))
    return value


@dataclass(frozen=True)
class VelocityConfig:
    mode: str = ABSOLUTE
    verified: bool = False
    max_speed: tuple[int, int] = VELOCITY_SPEED
    min_speed: int = VELOCITY_MIN_SPEED
    acceleration: float = VELOCITY_ACCELERATION
    deceleration: float = VELOCITY_DECELERATION
    kp: float = VELOCITY_KP
    hz: float = VELOCITY_HZ
    pulse_ms: int = VELOCITY_PULSE_MS
    tolerance_deg: float = VELOCITY_TOLERANCE_DEG
    directions: tuple[int, int] = (POSITIVE_DIRECTION, POSITIVE_DIRECTION)
    reversal_settle_s: float = REVERSAL_SETTLE_S
    reversal_timeout_s: float = REVERSAL_TIMEOUT_S
    direction_grace_s: float = DIRECTION_GRACE_S
    direction_tolerance_deg: float = DIRECTION_TOLERANCE_DEG
    brake_zone_deg: float = BRAKE_ZONE_DEG

    @classmethod
    def from_env(cls, env):
        config = cls(
            mode=read_choice(env, ENV_PTZ_MODE, ABSOLUTE, (ABSOLUTE, CONTINUOUS)),
            verified=read_choice(env, ENV_MOMENTARY_VERIFIED, VERIFIED_VALUES[0], VERIFIED_VALUES) == VERIFIED_VALUES[1],
            max_speed=(read_number(env, ENV_PAN_MAX_SPEED, VELOCITY_SPEED[0], VELOCITY_SPEED_RANGE, int),
                       read_number(env, ENV_TILT_MAX_SPEED, VELOCITY_SPEED[1], VELOCITY_SPEED_RANGE, int)),
            min_speed=read_number(env, ENV_MIN_SPEED, VELOCITY_MIN_SPEED, VELOCITY_SPEED_RANGE, int),
            acceleration=read_number(env, ENV_ACCELERATION, VELOCITY_ACCELERATION, VELOCITY_RAMP_RANGE),
            deceleration=read_number(env, ENV_DECELERATION, VELOCITY_DECELERATION, VELOCITY_RAMP_RANGE),
            kp=read_number(env, ENV_POSITION_KP, VELOCITY_KP, VELOCITY_KP_RANGE),
            hz=read_number(env, ENV_CONTROL_HZ, VELOCITY_HZ, VELOCITY_HZ_RANGE),
            pulse_ms=read_number(env, ENV_PULSE_MS, VELOCITY_PULSE_MS, (MIN_PULSE_MS, MAX_PULSE_MS), int),
            tolerance_deg=read_number(env, ENV_POSITION_TOLERANCE, VELOCITY_TOLERANCE_DEG, VELOCITY_TOLERANCE_RANGE),
            directions=tuple(read_number(env, key, POSITIVE_DIRECTION, (NEGATIVE_DIRECTION, POSITIVE_DIRECTION), int)
                             for key in (ENV_PAN_DIRECTION, ENV_TILT_DIRECTION)),
            reversal_settle_s=read_number(env, ENV_REVERSAL_SETTLE, REVERSAL_SETTLE_S, REVERSAL_SETTLE_RANGE),
            reversal_timeout_s=read_number(env, ENV_REVERSAL_TIMEOUT, REVERSAL_TIMEOUT_S, REVERSAL_TIMEOUT_RANGE),
            direction_grace_s=read_number(env, ENV_DIRECTION_GRACE, DIRECTION_GRACE_S, DIRECTION_GRACE_RANGE),
            direction_tolerance_deg=read_number(env, ENV_DIRECTION_TOLERANCE, DIRECTION_TOLERANCE_DEG,
                                                DIRECTION_TOLERANCE_RANGE),
            brake_zone_deg=read_number(env, ENV_BRAKE_ZONE, BRAKE_ZONE_DEG, BRAKE_ZONE_RANGE),
        )
        if 0 in config.directions:
            raise ValueError(MSG_MOTION_CONFIG.format(ENV_PAN_DIRECTION if config.directions[0] == 0 else ENV_TILT_DIRECTION))
        if (config.pulse_ms <= MS_PER_S / config.hz or config.min_speed > min(config.max_speed)
                or config.reversal_timeout_s <= config.reversal_settle_s):
            raise ValueError(MSG_VELOCITY_CONFIG)
        return config


@dataclass(frozen=True)
class MotionConfig:
    manual_step: tuple[int, int, int] = STEP
    tracking_step: tuple[int, int, int] = TRACK_STEP
    idle_poll_s: float = POLL_S
    manual_confirm_poll_s: float = CONFIRM_POLL_S
    tracking_confirm_poll_s: float = TRACK_CONFIRM_POLL_S
    confirm_timeout_s: float = CONFIRM_TIMEOUT_S
    confirm_samples: int = CONFIRM_SAMPLES
    velocity: VelocityConfig = field(default_factory=VelocityConfig)
    reconnect_interval_s: float = PTZ_RECONNECT_INTERVAL_S
    http_timeout_s: tuple[float, float] = PTZ_HTTP_TIMEOUT_S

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
            velocity=VelocityConfig.from_env(env),
            reconnect_interval_s=read_number(env, ENV_PTZ_RECONNECT_INTERVAL, PTZ_RECONNECT_INTERVAL_S,
                                             PTZ_RECONNECT_INTERVAL_RANGE),
            http_timeout_s=tuple(read_number(env, key, default, PTZ_HTTP_TIMEOUT_RANGE)
                                 for key, default in zip((ENV_PTZ_CONNECT_TIMEOUT, ENV_PTZ_READ_TIMEOUT),
                                                         PTZ_HTTP_TIMEOUT_S)),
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
