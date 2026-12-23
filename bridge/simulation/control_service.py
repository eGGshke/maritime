import json

import foxglove

from bridge.simulation import (
    ACTIONS,
    ACTION_FIELD,
    INVALID,
    JSON_ENCODING,
    OBJECT_TYPE,
    PING,
    PONG,
    REQUEST_TYPE,
    RESPONSE_TYPE,
    RESULTS,
    RESULT_FIELD,
    SCHEMA_ADDITIONAL_PROPERTIES,
    SCHEMA_ENCODING,
    SCHEMA_ENUM,
    SCHEMA_PROPERTIES,
    SCHEMA_REQUIRED,
    SCHEMA_TYPE,
    SERVICE_NAME,
    SERVICE_TYPE,
    STRING_TYPE,
)


def create_message_schema(name, field, values):
    spec = {
        SCHEMA_TYPE: OBJECT_TYPE,
        SCHEMA_PROPERTIES: {field: {SCHEMA_TYPE: STRING_TYPE, SCHEMA_ENUM: values}},
        SCHEMA_REQUIRED: [field],
        SCHEMA_ADDITIONAL_PROPERTIES: False,
    }

    return foxglove.MessageSchema(
        encoding=JSON_ENCODING,
        schema=foxglove.Schema(
            name=name,
            encoding=SCHEMA_ENCODING,
            data=json.dumps(spec).encode()
        ),
    )


def create_control_service(handler):
    schema = foxglove.ServiceSchema(
        SERVICE_TYPE,
        request=create_message_schema(REQUEST_TYPE, ACTION_FIELD, ACTIONS),
        response=create_message_schema(RESPONSE_TYPE, RESULT_FIELD, RESULTS),
    )

    return foxglove.Service(SERVICE_NAME, schema=schema, handler=handler)


def encode_response(result):
    return json.dumps({RESULT_FIELD: result}).encode()


def handle_control_request(request):
    if request.encoding != JSON_ENCODING:
        return encode_response(INVALID)

    try:
        payload = json.loads(request.payload)
    except (json.JSONDecodeError, UnicodeDecodeError):
        return encode_response(INVALID)

    if payload == {ACTION_FIELD: PING}:
        return encode_response(PONG)

    return encode_response(INVALID)
