import json

import foxglove

JSON_ENCODING = "json"
SCHEMA_ENCODING = "jsonschema"
SCHEMA_TYPE = "type"
SCHEMA_PROPERTIES = "properties"
SCHEMA_ENUM = "enum"
SCHEMA_REQUIRED = "required"
SCHEMA_ADDITIONAL_PROPERTIES = "additionalProperties"
OBJECT_TYPE = "object"
STRING_TYPE = "string"

SERVICE_NAME = "/sim/control"
SERVICE_TYPE = "SimControl"
REQUEST_TYPE = "SimRequest"
RESPONSE_TYPE = "SimReply"
ACTION_FIELD = "action"
RESULT_FIELD = "result"

PING = "ping"
PONG = "pong"
INVALID = "invalid"
ACTIONS = (PING, "pause", "step_125", "play")
RESULTS = (
    PONG, INVALID, "stale", "busy", "pause_required", "accepted", "rejected", "unknown",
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
