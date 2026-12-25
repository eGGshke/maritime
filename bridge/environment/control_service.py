import json
import math
from dataclasses import dataclass
from functools import partial

import foxglove

from bridge import JSON_ENCODING
from bridge.recording import CLIENT_ID, COMMAND, SOURCE, OPERATOR
from bridge.recording.session import record_event
from bridge.environment import EVENTS_TOPIC
from bridge.environment import (
    ACTION_FIELD, ACTIONS, EAST_FIELD, EXCLUSIVE_MAXIMUM_KEY,
    INVALID, INVALID_ACTION, INVALID_ENCODING, INVALID_FIELDS,
    INVALID_JSON, INVALID_TARGET, INVALID_VALUES,
    MAXIMUM_KEY, MINIMUM_KEY, NORTH_FIELD, NOT_IMPLEMENTED,
    OPERATION_ID_FIELD, REASON_FIELD, REQUEST_TYPE,
    RESET, RESET_FIELDS, FOXGLOVE_RESPONSE_SCHEMA, RESPONSE_TYPE, RESULT_FIELD,
    SCHEMA_ENCODING, SERVICE_NAME, SERVICE_TYPE, SET_FIELDS,
    TARGET_FIELD, TARGETS, UNSUPPORTED, VALUES_FIELD, VECTOR_TARGETS,
    build_value_properties,
    build_foxglove_request_schema
)


@dataclass(frozen=True, slots=True)
class EnvironmentReply:
    result: str
    operation_id: str | None = None
    reason: str | None = None


def encode_response(reply):
    return json.dumps({
        RESULT_FIELD: reply.result,
        OPERATION_ID_FIELD: reply.operation_id,
        REASON_FIELD: reply.reason,
    }).encode()


def unique_fields(pairs):
    payload = dict(pairs)

    if len(payload) != len(pairs):
        raise ValueError

    return payload


def reject_nonfinite(value):
    raise ValueError


def valid_number(value, spec):
    if type(value) not in (int, float):
        return False

    if isinstance(value, float) and not math.isfinite(value):
        return False

    if value < spec[MINIMUM_KEY]:
        return False

    if MAXIMUM_KEY in spec and value > spec[MAXIMUM_KEY]:
        return False

    if EXCLUSIVE_MAXIMUM_KEY in spec:
        if value >= spec[EXCLUSIVE_MAXIMUM_KEY]:
            return False

    return True


def valid_values(target, values, value_properties):
    properties = value_properties[target]

    if not isinstance(values, dict):
        return False

    if values.keys() != properties.keys():
        return False

    if not all(valid_number(values[field], spec)
               for field, spec in properties.items()):
        return False

    if target in VECTOR_TARGETS:
        speed = math.hypot(values[EAST_FIELD], values[NORTH_FIELD])

        if speed > properties[EAST_FIELD][MAXIMUM_KEY]:
            return False

    return True


def _handle_control_request(request, *, on_command, value_properties):
    if request.encoding != JSON_ENCODING:
        return encode_response(EnvironmentReply(INVALID, reason=INVALID_ENCODING))

    try:
        payload = json.loads(
            request.payload,
            object_pairs_hook=unique_fields,
            parse_constant=reject_nonfinite,
        )
    except (ValueError, TypeError, RecursionError):
        return encode_response(EnvironmentReply(INVALID, reason=INVALID_JSON))

    if not isinstance(payload, dict):
        return encode_response(EnvironmentReply(INVALID, reason=INVALID_FIELDS))

    target = payload.get(TARGET_FIELD)
    action = payload.get(ACTION_FIELD)

    if not isinstance(target, str) or target not in TARGETS:
        return encode_response(EnvironmentReply(INVALID, reason=INVALID_TARGET))

    if not isinstance(action, str) or action not in ACTIONS:
        return encode_response(EnvironmentReply(INVALID, reason=INVALID_ACTION))

    expected_fields = RESET_FIELDS if action == RESET else SET_FIELDS

    if payload.keys() != expected_fields:
        return encode_response(EnvironmentReply(INVALID, reason=INVALID_FIELDS))

    values = payload.get(VALUES_FIELD)

    if action != RESET and not valid_values(target, values, value_properties):
        return encode_response(EnvironmentReply(INVALID, reason=INVALID_VALUES))

    return encode_response(on_command(request.client_id, target, action, values))


def handle_control_request(request, *, on_command, value_properties):
    response = _handle_control_request(request, on_command=on_command, value_properties=value_properties)
    result = json.loads(response)
    if result[RESULT_FIELD] == INVALID:
        record_event(EVENTS_TOPIC, {CLIENT_ID: getattr(request, CLIENT_ID, None), SOURCE: OPERATOR,
                                   TARGET_FIELD: None, ACTION_FIELD: None, **result}, kind=COMMAND)
    return response


def create_message_schema(name, spec):
    return foxglove.MessageSchema(
        encoding=JSON_ENCODING,
        schema=foxglove.Schema(
            name=name,
            encoding=SCHEMA_ENCODING,
            data=json.dumps(spec).encode(),
        ),
    )


def reject_unimplemented(client_id, target, action, values):
    return EnvironmentReply(UNSUPPORTED, reason=NOT_IMPLEMENTED)


def create_environment_control_service(on_command=reject_unimplemented, *, limits):
    value_properties = build_value_properties(limits)

    schema = foxglove.ServiceSchema(
        SERVICE_TYPE,
        request=create_message_schema(
            REQUEST_TYPE, build_foxglove_request_schema(value_properties)
        ),
        response=create_message_schema(RESPONSE_TYPE, FOXGLOVE_RESPONSE_SCHEMA),
    )

    return foxglove.Service(
        SERVICE_NAME,
        schema=schema,
        handler=partial(
            handle_control_request,
            on_command=on_command,
            value_properties=value_properties,
        ),
    )
