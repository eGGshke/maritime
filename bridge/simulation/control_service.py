import json
import foxglove

def create_message_schema(name, field, values):
    spec = {
        "type": "object",
        "properties": {field: {"type": "string", "enum": values}},
        "required": [field],
        "additionalProperties": False,
    }

    return foxglove.MessageSchema(
        encoding="json",
        schema=foxglove.Schema(
            name=name,
            encoding="jsonschema",
            data=json.dumps(spec).encode()
        ),
    )


def create_control_service(handler):
    schema = foxglove.ServiceSchema(
        "SimControl",
        request=create_message_schema("SimRequest", "action", ["ping", "pause", "step_125", "play"]),
        response=create_message_schema("SimReply", "result", [
            "pong", "invalid", "stale", "busy", "pause_required",
            "accepted", "rejected", "unknown",
        ]),
    )

    return foxglove.Service("/sim/control", schema=schema, handler=handler)


def encode_response(result):
    return json.dumps({"result": result}).encode()


def handle_control_request(request):
    if request.encoding != "json":
        return encode_response("invalid")

    try:
        payload = json.loads(request.payload)
    except (json.JSONDecodeError, UnicodeDecodeError):
        return encode_response("invalid")

    if payload == {"action": "ping"}:
        return encode_response("pong")

    return encode_response("invalid")
