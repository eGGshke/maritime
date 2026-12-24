import json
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


def handle_control_request(request, *, on_command):
    if request.encoding != JSON_ENCODING:
        return encode_response(INVALID)

    try:
        payload = json.loads(
            request.payload,
            object_pairs_hook=unique_fields,
        )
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

    result = on_command(engine, action)

    return encode_response(
        result if result in RESULTS else UNKNOWN
    )


def reject_unimplemented(engine, action):
    return REJECTED


def create_engine_control_service(on_command=reject_unimplemented):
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
        ),
    )
