"""Два предустановленных положения одного выхода автопилота."""

import json
import logging
from threading import Lock
from time import monotonic

import foxglove
from pymavlink.dialects.v20 import ardupilotmega as mav

from . import (
    BUSY, CHANNEL, DISABLED, ENCODING, HEARTBEAT, HEARTBEAT_MAX_AGE_S, INVALID,
    JSON_SCHEMA, OFFLINE, POSITION, POSITIONS, PWM_US, RESULT, SEND_ERROR, SENT,
    SERVO_REPLY, SERVO_REPLY_SCHEMA, SERVO_REQUEST, SERVO_REQUEST_SCHEMA,
    SERVO_RESULT_TOPIC, SERVO_SERVICE, SERVO_SOURCE_ID, SERVO_TYPE, UNKNOWN,
)

LOGGER = logging.getLogger(__name__)


class ServoControl:
    def __init__(self, system_id, settings):
        self._target = system_id
        self._channel, *pulses = settings
        self._pulses = dict(zip(POSITIONS, pulses, strict=True))
        self._encoder = mav.MAVLink(None, srcSystem=SERVO_SOURCE_ID, srcComponent=mav.MAV_COMP_ID_MISSIONPLANNER)
        self._route = None
        self._route_lock = Lock()
        self._sending = Lock()

    def observe(self, message, connection, sender):
        if (message.get_type() != HEARTBEAT or message.get_srcSystem() != self._target
                or message.get_srcComponent() != mav.MAV_COMP_ID_AUTOPILOT1
                or message.autopilot == mav.MAV_AUTOPILOT_INVALID):
            return
        with self._route_lock:
            self._route = (connection, sender, monotonic())

    def disconnect(self):
        with self._route_lock:
            self._route = None

    def move(self, position):
        if not self._sending.acquire(blocking=False):
            return {RESULT: BUSY}
        try:
            with self._route_lock:
                route = self._route
            if route is None or monotonic() - route[2] >= HEARTBEAT_MAX_AGE_S:
                return {RESULT: OFFLINE}
            connection, sender, _ = route
            pulse = self._pulses[position]
            command = self._encoder.command_long_encode(
                self._target, mav.MAV_COMP_ID_AUTOPILOT1, mav.MAV_CMD_DO_SET_SERVO,
                0, self._channel, pulse, 0, 0, 0, 0, 0,
            )
            frame = command.pack(self._encoder)
            self._encoder.seq = (self._encoder.seq + 1) % 256
            if sender is None:
                connection.sendall(frame)
            else:
                connection.sendto(frame, sender)
            return {RESULT: SENT, CHANNEL: self._channel, PWM_US: pulse}
        except OSError as error:
            LOGGER.warning(SEND_ERROR, error)
            return {RESULT: UNKNOWN}
        finally:
            self._sending.release()


def _schema(name, spec):
    return foxglove.MessageSchema(
        encoding=ENCODING,
        schema=foxglove.Schema(name=name, encoding=JSON_SCHEMA, data=json.dumps(spec).encode()),
    )


def create_servo_service(control):
    results = foxglove.Channel(SERVO_RESULT_TOPIC, schema=SERVO_REPLY_SCHEMA)

    def respond(reply):
        results.log(reply)
        return json.dumps(reply).encode()

    def handler(request):
        if request.encoding != ENCODING:
            return respond({RESULT: INVALID})
        try:
            payload = json.loads(request.payload)
        except (ValueError, RecursionError):
            return respond({RESULT: INVALID})
        if not isinstance(payload, dict) or payload.keys() != {POSITION} or payload[POSITION] not in POSITIONS:
            return respond({RESULT: INVALID})
        reply = control.move(payload[POSITION]) if control else {RESULT: DISABLED}
        return respond({POSITION: payload[POSITION], **reply})

    schema = foxglove.ServiceSchema(
        SERVO_TYPE,
        request=_schema(SERVO_REQUEST, SERVO_REQUEST_SCHEMA),
        response=_schema(SERVO_REPLY, SERVO_REPLY_SCHEMA),
    )
    return foxglove.Service(SERVO_SERVICE, schema=schema, handler=handler)
