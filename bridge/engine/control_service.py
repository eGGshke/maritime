import json
from uuid import uuid4
from bridge.recording import (
    COMMAND, RESULT, COMMAND_ID, CLIENT_ID, SOURCE, OPERATOR, ENGINE_EVENTS_TOPIC, SIM_TIME_SOURCE, WORLD_STATS_SOURCE,
)
from bridge.recording.session import record_event
from bridge.simulation import SIM_TIME_FIELD, AGE_FIELD, FRESH_FIELD
from functools import partial

import foxglove

from bridge import JSON_ENCODING
from bridge.engine import (
    ACTION_FIELD,
    ACTIONS,
    ENGINE_FIELD,
    ENGINES,
    INVALID,
    REJECTED,
    REQUEST_SCHEMA,
    REQUEST_TYPE,
    RESPONSE_SCHEMA,
    RESPONSE_TYPE,
    RESULT_FIELD,
    RESULTS,
    SCHEMA_ENCODING,
    SERVICE_NAME,
    SERVICE_TYPE,
    UNKNOWN,
)


def create_message_schema(name, spec):
    return foxglove.MessageSchema(
        encoding=JSON_ENCODING,
        schema=foxglove.Schema(
            name=name,
            encoding=SCHEMA_ENCODING,
            data=json.dumps(spec).encode(),
        ),
    )


def encode_response(result):
    return json.dumps({RESULT_FIELD: result}).encode()


def unique_fields(pairs):
    payload = dict(pairs)

    if len(payload) != len(pairs):
        raise ValueError

    return payload


def _handle_control_request(request, *, on_command):
    if request.encoding != JSON_ENCODING:
        return encode_response(INVALID)

    try:
        payload = json.loads(request.payload, object_pairs_hook=unique_fields)
    except (ValueError, TypeError, RecursionError):
        return encode_response(INVALID)

    if not isinstance(payload, dict):
        return encode_response(INVALID)

    if payload.keys() != {ENGINE_FIELD, ACTION_FIELD}:
        return encode_response(INVALID)

    engine = payload[ENGINE_FIELD]
    action = payload[ACTION_FIELD]

    if not isinstance(engine, str) or engine not in ENGINES:
        return encode_response(INVALID)

    if not isinstance(action, str) or action not in ACTIONS:
        return encode_response(INVALID)

    result = on_command(request.client_id, engine, action)

    return encode_response(result if result in RESULTS else UNKNOWN)


def handle_control_request(request, *, on_command, world_snapshot=None):
    client = getattr(request, CLIENT_ID, None)
    details = {COMMAND_ID: str(uuid4()), CLIENT_ID: client if type(client) is int else None,
               SOURCE: OPERATOR, ENGINE_FIELD: None, ACTION_FIELD: None}

    def log_event(kind, fields):
        # У запроса и ответа разные моменты приёма. Не экстраполируем устаревшие часы мира.
        world = world_snapshot() if world_snapshot else None
        if world and world.get(FRESH_FIELD):
            fields = {**fields, SIM_TIME_FIELD: world[SIM_TIME_FIELD], AGE_FIELD: world[AGE_FIELD],
                      SIM_TIME_SOURCE: WORLD_STATS_SOURCE}
        record_event(ENGINE_EVENTS_TOPIC, fields, kind=kind)

    def command(client_id, engine, action):
        details.update({ENGINE_FIELD: engine, ACTION_FIELD: action})
        log_event(COMMAND, details)
        return on_command(client_id, engine, action)

    response = _handle_control_request(request, on_command=command)
    if details[ENGINE_FIELD] is None:
        log_event(COMMAND, details)
    log_event(RESULT, {**details, **json.loads(response)})
    return response


def reject_unimplemented(client_id, engine, action):
    return REJECTED


def create_engine_control_service(on_command=reject_unimplemented, *, world_snapshot=None):
    schema = foxglove.ServiceSchema(
        SERVICE_TYPE,
        request=create_message_schema(
            REQUEST_TYPE, REQUEST_SCHEMA,
        ),
        response=create_message_schema(
            RESPONSE_TYPE, RESPONSE_SCHEMA,
        ),
    )

    return foxglove.Service(
        SERVICE_NAME,
        schema=schema,
        handler=partial(
            handle_control_request,
            on_command=on_command,
            world_snapshot=world_snapshot,
        ),
    )
