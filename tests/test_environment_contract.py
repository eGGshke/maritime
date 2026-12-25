import json
import unittest
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, call

from bridge.config.environment import EnvironmentLimits, load_environment_limits
from bridge.environment import RESPONSE_SCHEMA, build_request_schema, build_value_properties
from bridge.environment.control_service import (
    EnvironmentReply, create_environment_control_service, handle_control_request,
    reject_unimplemented,
)


CLIENT = 42
JSON_ENCODING = 'json'
BINARY_ENCODING = 'binary'
SERVICE = '/sim/environment/control'
SERVICE_TYPE = 'EnvironmentControl'
REQUEST_TYPE = 'EnvironmentRequest'
RESPONSE_TYPE = 'EnvironmentReply'
SCHEMA_ENCODING = 'jsonschema'
TARGET, ACTION, VALUES = 'target', 'action', 'values'
RESULT, OPERATION_ID, REASON = 'result', 'operation_id', 'reason'
WIND, CURRENT, WAVES, LIGHT = 'wind', 'current', 'waves', 'light'
SET, RESET = 'set', 'reset'
TARGETS = (WIND, CURRENT, WAVES, LIGHT)
RESULTS = ('accepted', 'invalid', 'stale', 'paused', 'busy', 'unsupported', 'rejected')
ACCEPTED, INVALID, UNSUPPORTED = 'accepted', 'invalid', 'unsupported'
INVALID_ENCODING = 'invalid_encoding'
INVALID_JSON = 'invalid_json'
INVALID_FIELDS = 'invalid_fields'
INVALID_TARGET = 'invalid_target'
INVALID_ACTION = 'invalid_action'
INVALID_VALUES = 'invalid_values'
NOT_IMPLEMENTED = 'not_implemented'
OP_ID = 'environment-test-operation'
EAST, NORTH = 'east_mps', 'north_mps'
HEIGHT, PERIOD, DIRECTION = 'height_m', 'period_s', 'direction_deg'
DIFFUSE = 'diffuse_scale'

DEFAULT_LIMITS = EnvironmentLimits(
    wind_max_mps=40, current_max_mps=5,
    height_min_m=0, height_max_m=5,
    period_min_s=2, period_max_s=20,
    diffuse_min=0, diffuse_max=1,
)
CUSTOM_CONFIG_PATH = Path(__file__).parent / 'fixtures' / 'environment.toml'
CUSTOM_LIMITS = EnvironmentLimits(
    wind_max_mps=20, current_max_mps=8,
    height_min_m=0.5, height_max_m=10,
    period_min_s=3, period_max_s=25,
    diffuse_min=0.2, diffuse_max=0.9,
)
CUSTOM_VALUE_PROPERTIES = {
    WIND: {
        EAST: {'type': 'number', 'minimum': -20, 'maximum': 20},
        NORTH: {'type': 'number', 'minimum': -20, 'maximum': 20},
    },
    CURRENT: {
        EAST: {'type': 'number', 'minimum': -8, 'maximum': 8},
        NORTH: {'type': 'number', 'minimum': -8, 'maximum': 8},
    },
    WAVES: {
        HEIGHT: {'type': 'number', 'minimum': 0.5, 'maximum': 10},
        PERIOD: {'type': 'number', 'minimum': 3, 'maximum': 25},
        DIRECTION: {'type': 'number', 'minimum': 0, 'exclusiveMaximum': 360},
    },
    LIGHT: {DIFFUSE: {'type': 'number', 'minimum': 0.2, 'maximum': 0.9}},
}
CUSTOM_VALID_SETS = (
    (WIND, {EAST: 12, NORTH: 16}),
    (CURRENT, {EAST: 8, NORTH: 0}),
    (WAVES, {HEIGHT: 0.5, PERIOD: 3, DIRECTION: 0}),
    (WAVES, {HEIGHT: 10, PERIOD: 25, DIRECTION: 359.999}),
    (LIGHT, {DIFFUSE: 0.2}),
    (LIGHT, {DIFFUSE: 0.9}),
)
CUSTOM_INVALID_SETS = (
    (WIND, {EAST: 16, NORTH: 16}),
    (WIND, {EAST: 20.01, NORTH: 0}),
    (CURRENT, {EAST: 6, NORTH: 6}),
    (WAVES, {HEIGHT: 0, PERIOD: 5, DIRECTION: 0}),
    (WAVES, {HEIGHT: 10.01, PERIOD: 5, DIRECTION: 0}),
    (WAVES, {HEIGHT: 1, PERIOD: 2, DIRECTION: 0}),
    (WAVES, {HEIGHT: 1, PERIOD: 25.01, DIRECTION: 0}),
    (WAVES, {HEIGHT: 1, PERIOD: 5, DIRECTION: 360}),
    (LIGHT, {DIFFUSE: 0}),
    (LIGHT, {DIFFUSE: 1}),
)
INVALID_LIMITS = (
    {'wind_max_mps': -1},
    {'current_max_mps': True},
    {'current_max_mps': float('nan')},
    {'height_min_m': -1},
    {'height_min_m': 6},
    {'height_max_m': float('inf')},
    {'period_min_s': 0},
    {'period_min_s': 21},
    {'diffuse_min': 0.8, 'diffuse_max': 0.5},
    {'diffuse_max': 1.01},
)
SCHEMA_ONE_OF = 'oneOf'
SCHEMA_PROPERTIES = 'properties'
SCHEMA_CONST = 'const'

EXPECTED_VALUE_PROPERTIES = {
    WIND: {
        EAST: {'type': 'number', 'minimum': -40, 'maximum': 40},
        NORTH: {'type': 'number', 'minimum': -40, 'maximum': 40},
    },
    CURRENT: {
        EAST: {'type': 'number', 'minimum': -5, 'maximum': 5},
        NORTH: {'type': 'number', 'minimum': -5, 'maximum': 5},
    },
    WAVES: {
        HEIGHT: {'type': 'number', 'minimum': 0, 'maximum': 5},
        PERIOD: {'type': 'number', 'minimum': 2, 'maximum': 20},
        DIRECTION: {'type': 'number', 'minimum': 0, 'exclusiveMaximum': 360},
    },
    LIGHT: {DIFFUSE: {'type': 'number', 'minimum': 0, 'maximum': 1}},
}
EXPECTED_REQUEST_SCHEMA = {
    'type': 'object',
    'properties': {
        TARGET: {'type': 'string', 'enum': list(TARGETS)},
        ACTION: {'type': 'string', 'enum': [SET, RESET]},
        VALUES: {'type': 'object'},
    },
    'required': [TARGET, ACTION],
    'additionalProperties': False,
    'oneOf': [
        {'properties': {ACTION: {'const': RESET}}, 'not': {'required': [VALUES]}},
        *[
            {
                'properties': {
                    TARGET: {'const': target},
                    ACTION: {'const': SET},
                    VALUES: {
                        'type': 'object',
                        'properties': properties,
                        'required': list(properties),
                        'additionalProperties': False,
                    },
                },
                'required': [VALUES],
            }
            for target, properties in EXPECTED_VALUE_PROPERTIES.items()
        ],
    ],
}
EXPECTED_RESPONSE_SCHEMA = {
    'type': 'object',
    'properties': {
        RESULT: {'type': 'string', 'enum': list(RESULTS)},
        OPERATION_ID: {'type': ['string', 'null']},
        REASON: {'type': ['string', 'null']},
    },
    'required': [RESULT, OPERATION_ID, REASON],
    'additionalProperties': False,
}

EXPECTED_FOXGLOVE_REQUEST_SCHEMA = {
    'type': 'object',
    'properties': {
        TARGET: {'type': 'string', 'enum': list(TARGETS)},
        ACTION: {'type': 'string', 'enum': [SET, RESET]},
        VALUES: {
            'type': 'object',
            'properties': {
                **EXPECTED_VALUE_PROPERTIES[WIND],
                **EXPECTED_VALUE_PROPERTIES[WAVES],
                **EXPECTED_VALUE_PROPERTIES[LIGHT],
            },
            'additionalProperties': False,
        },
    },
    'required': [TARGET, ACTION],
    'additionalProperties': False,
}
EXPECTED_FOXGLOVE_RESPONSE_SCHEMA = {
    'type': 'object',
    'properties': {RESULT: {'type': 'string', 'enum': list(RESULTS)}},
    'required': [RESULT],
    'additionalProperties': True,
}

VALID_SETS = (
    (WIND, {EAST: 0, NORTH: 0}),
    (WIND, {EAST: 24, NORTH: 32}),
    (WIND, {EAST: -40, NORTH: 0}),
    (CURRENT, {EAST: 0, NORTH: 0}),
    (CURRENT, {EAST: 3, NORTH: 4}),
    (CURRENT, {EAST: -5, NORTH: 0}),
    (WAVES, {HEIGHT: 0, PERIOD: 2, DIRECTION: 0}),
    (WAVES, {HEIGHT: 5, PERIOD: 20, DIRECTION: 359.999}),
    (WAVES, {HEIGHT: 5, PERIOD: 2, DIRECTION: 90}),
    (LIGHT, {DIFFUSE: 0}),
    (LIGHT, {DIFFUSE: 1}),
    (LIGHT, {DIFFUSE: 0.5}),
)
INVALID_SETS = (
    (WIND, {EAST: 32, NORTH: 32}),
    (WIND, {EAST: 40.01, NORTH: 0}),
    (WIND, {EAST: 1}),
    (WIND, {EAST: True, NORTH: 0}),
    (CURRENT, {EAST: 4, NORTH: 4}),
    (CURRENT, {EAST: -5.01, NORTH: 0}),
    (CURRENT, {EAST: '3', NORTH: 4}),
    (CURRENT, {EAST: 0, NORTH: 0, DIFFUSE: 1}),
    (WAVES, {HEIGHT: -0.01, PERIOD: 5, DIRECTION: 0}),
    (WAVES, {HEIGHT: 5.01, PERIOD: 5, DIRECTION: 0}),
    (WAVES, {HEIGHT: 1, PERIOD: 0, DIRECTION: 0}),
    (WAVES, {HEIGHT: 1, PERIOD: 1.99, DIRECTION: 0}),
    (WAVES, {HEIGHT: 1, PERIOD: 20.01, DIRECTION: 0}),
    (WAVES, {HEIGHT: 1, PERIOD: 5, DIRECTION: -0.01}),
    (WAVES, {HEIGHT: 1, PERIOD: 5, DIRECTION: 360}),
    (WAVES, {HEIGHT: 1, PERIOD: 5}),
    (LIGHT, {DIFFUSE: -0.01}),
    (LIGHT, {DIFFUSE: 1.01}),
    (LIGHT, {DIFFUSE: None}),
    (LIGHT, {DIFFUSE: False}),
    (LIGHT, {}),
    (LIGHT, None),
    (LIGHT, []),
)
INVALID_PAYLOADS = (
    (b'{"target":"fog","action":"reset"}', INVALID_TARGET),
    (b'{"action":"reset"}', INVALID_TARGET),
    (b'{"target":[],"action":"reset"}', INVALID_TARGET),
    (b'{"target":"wind","action":"start"}', INVALID_ACTION),
    (b'{"target":"wind"}', INVALID_ACTION),
    (b'{"target":"wind","action":true}', INVALID_ACTION),
    (b'{"target":"wind","action":"set"}', INVALID_FIELDS),
    (b'{"target":"wind","action":"reset","values":{}}', INVALID_FIELDS),
    (b'{"target":"wind","action":"reset","values":null}', INVALID_FIELDS),
    (b'{"target":"wind","action":"reset","extra":1}', INVALID_FIELDS),
    (b'{"target":"wind","target":"waves","action":"reset"}', INVALID_JSON),
    (b'{"target":"wind","action":"set","values":{"east_mps":0,"east_mps":1,"north_mps":0}}', INVALID_JSON),
    (b'{"target":"light","action":"set","values":{"diffuse_scale":NaN}}', INVALID_JSON),
    (b'{"target":"light","action":"set","values":{"diffuse_scale":Infinity}}', INVALID_JSON),
    (b'{"target":"light","action":"set","values":{"diffuse_scale":-Infinity}}', INVALID_JSON),
    (b'{"target":"light","action":"set","values":{"diffuse_scale":1e309}}', INVALID_VALUES),
    (b'[]', INVALID_FIELDS),
    (b'null', INVALID_FIELDS),
    (b'{"target":', INVALID_JSON),
    (b'\xff', INVALID_JSON),
)


class EnvironmentContractTest(unittest.TestCase):
    @staticmethod
    def request(payload, handler, encoding=JSON_ENCODING, *, limits=DEFAULT_LIMITS):
        request = SimpleNamespace(client_id=CLIENT, encoding=encoding, payload=payload)
        return json.loads(handle_control_request(
            request, on_command=handler, value_properties=build_value_properties(limits)
        ))

    def assert_invalid(self, payload, reason, encoding=JSON_ENCODING, *, limits=DEFAULT_LIMITS):
        handler = Mock()
        self.assertEqual(self.request(payload, handler, encoding, limits=limits), {
            RESULT: INVALID, OPERATION_ID: None, REASON: reason,
        })
        handler.assert_not_called()

    def test_valid_sets(self):
        for target, values in VALID_SETS:
            with self.subTest(target=target, values=values):
                handler = Mock(return_value=EnvironmentReply(ACCEPTED, OP_ID))
                payload = json.dumps({TARGET: target, ACTION: SET, VALUES: values}).encode()
                self.assertEqual(self.request(payload, handler), {
                    RESULT: ACCEPTED, OPERATION_ID: OP_ID, REASON: None,
                })
                handler.assert_called_once_with(CLIENT, target, SET, values)

    def test_resets(self):
        for target in TARGETS:
            with self.subTest(target=target):
                handler = Mock(return_value=EnvironmentReply(ACCEPTED, OP_ID))
                payload = json.dumps({TARGET: target, ACTION: RESET}).encode()
                for _ in range(2):
                    self.assertEqual(self.request(payload, handler), {
                        RESULT: ACCEPTED, OPERATION_ID: OP_ID, REASON: None,
                    })
                self.assertEqual(handler.call_args_list, [call(CLIENT, target, RESET, None)] * 2)

    def test_invalid_values(self):
        for target, values in INVALID_SETS:
            with self.subTest(target=target, values=values):
                payload = json.dumps({TARGET: target, ACTION: SET, VALUES: values}).encode()
                self.assert_invalid(payload, INVALID_VALUES)

    def test_invalid_payloads(self):
        for payload, reason in INVALID_PAYLOADS:
            with self.subTest(payload=payload):
                self.assert_invalid(payload, reason)

    def test_invalid_encoding(self):
        payload = json.dumps({TARGET: WIND, ACTION: RESET}).encode()
        self.assert_invalid(payload, INVALID_ENCODING, BINARY_ENCODING)

    def test_default_handler_does_not_accept_operations(self):
        for target in TARGETS:
            with self.subTest(target=target):
                payload = json.dumps({TARGET: target, ACTION: RESET}).encode()
                self.assertEqual(self.request(payload, reject_unimplemented), {
                    RESULT: UNSUPPORTED, OPERATION_ID: None, REASON: NOT_IMPLEMENTED,
                })

    def test_service_schema(self):
        service = create_environment_control_service(limits=DEFAULT_LIMITS)
        self.assertEqual((service.name, service.schema.name), (SERVICE, SERVICE_TYPE))

        for message, name, expected in (
            (service.schema.request, REQUEST_TYPE, EXPECTED_FOXGLOVE_REQUEST_SCHEMA),
            (service.schema.response, RESPONSE_TYPE, EXPECTED_FOXGLOVE_RESPONSE_SCHEMA),
        ):
            with self.subTest(schema=name):
                self.assertEqual(message.encoding, JSON_ENCODING)
                self.assertEqual(message.schema.name, name)
                self.assertEqual(message.schema.encoding, SCHEMA_ENCODING)
                self.assertEqual(json.loads(message.schema.data), expected)

    def test_strict_contract_schema_preserved(self):
        request = build_request_schema(build_value_properties(DEFAULT_LIMITS))
        self.assertEqual(json.loads(json.dumps(request)), EXPECTED_REQUEST_SCHEMA)
        self.assertEqual(json.loads(json.dumps(RESPONSE_SCHEMA)), EXPECTED_RESPONSE_SCHEMA)

    def test_advertised_vector_range_is_union(self):
        limits = replace(DEFAULT_LIMITS, wind_max_mps=4, current_max_mps=8)
        service = create_environment_control_service(limits=limits)
        schema = json.loads(service.schema.request.schema.data)
        values = schema[SCHEMA_PROPERTIES][VALUES][SCHEMA_PROPERTIES]
        for field in (EAST, NORTH):
            self.assertEqual(values[field], {'type': 'number', 'minimum': -8, 'maximum': 8})

        payload = json.dumps({TARGET: WIND, ACTION: SET, VALUES: {EAST: 6, NORTH: 0}}).encode()
        self.assert_invalid(payload, INVALID_VALUES, limits=limits)
        handler = Mock(return_value=EnvironmentReply(ACCEPTED, OP_ID))
        payload = json.dumps({TARGET: CURRENT, ACTION: SET, VALUES: {EAST: 6, NORTH: 0}}).encode()
        self.assertEqual(self.request(payload, handler, limits=limits), {
            RESULT: ACCEPTED, OPERATION_ID: OP_ID, REASON: None,
        })

    def test_configured_limits(self):
        limits = load_environment_limits(CUSTOM_CONFIG_PATH)
        self.assertEqual(limits, CUSTOM_LIMITS)
        service = create_environment_control_service(limits=limits)
        schema = json.loads(service.schema.request.schema.data)
        advertised_values = schema[SCHEMA_PROPERTIES][VALUES][SCHEMA_PROPERTIES]
        self.assertEqual(advertised_values, {
            **CUSTOM_VALUE_PROPERTIES[WIND],
            **CUSTOM_VALUE_PROPERTIES[WAVES],
            **CUSTOM_VALUE_PROPERTIES[LIGHT],
        })
        strict_schema = build_request_schema(build_value_properties(limits))
        strict_values = {
            branch[SCHEMA_PROPERTIES][TARGET][SCHEMA_CONST]:
                branch[SCHEMA_PROPERTIES][VALUES][SCHEMA_PROPERTIES]
            for branch in strict_schema[SCHEMA_ONE_OF]
            if TARGET in branch[SCHEMA_PROPERTIES]
        }
        self.assertEqual(strict_values, CUSTOM_VALUE_PROPERTIES)

        for target, values in CUSTOM_VALID_SETS:
            with self.subTest(target=target, values=values):
                handler = Mock(return_value=EnvironmentReply(ACCEPTED, OP_ID))
                payload = json.dumps({TARGET: target, ACTION: SET, VALUES: values}).encode()
                self.assertEqual(self.request(payload, handler, limits=limits), {
                    RESULT: ACCEPTED, OPERATION_ID: OP_ID, REASON: None,
                })
                handler.assert_called_once_with(CLIENT, target, SET, values)

        for target, values in CUSTOM_INVALID_SETS:
            with self.subTest(target=target, values=values):
                payload = json.dumps({TARGET: target, ACTION: SET, VALUES: values}).encode()
                self.assert_invalid(payload, INVALID_VALUES, limits=limits)

        for target in TARGETS:
            with self.subTest(target=target):
                handler = Mock(return_value=EnvironmentReply(ACCEPTED, OP_ID))
                payload = json.dumps({TARGET: target, ACTION: RESET}).encode()
                self.assertEqual(self.request(payload, handler, limits=limits), {
                    RESULT: ACCEPTED, OPERATION_ID: OP_ID, REASON: None,
                })
                handler.assert_called_once_with(CLIENT, target, RESET, None)

    def test_invalid_configuration_values(self):
        for changes in INVALID_LIMITS:
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                replace(DEFAULT_LIMITS, **changes)
