"""Регрессия: nullable JSON-схемы не мешают регистрации каналов Lichtblick."""

import copy
import unittest

from bridge.environment import EVENTS_SCHEMA, STATE_SCHEMA
from bridge.metrics import METRICS_SCHEMA
from bridge.recording import JOURNAL_SCHEMA
from bridge.telemetry import ENGINE_STATE_SCHEMA
from bridge.visualization.schema import display_schema
from tests.p008_live import MODULES_SCHEMA, RADAR_SCHEMA, RUDDER_SCHEMA

TYPE = "type"
NULL = "null"
NULLABLE = "nullable"
PROPERTIES = "properties"
OBJECT = "object"
NUMBER = "number"
BOOLEAN = "boolean"
STRING = "string"
INTEGER = "integer"
SCHEMAS = (ENGINE_STATE_SCHEMA, STATE_SCHEMA, EVENTS_SCHEMA, METRICS_SCHEMA, JOURNAL_SCHEMA,
           MODULES_SCHEMA, RUDDER_SCHEMA, RADAR_SCHEMA)


class VisualizationSchemaTest(unittest.TestCase):
    def test_nullable_types_are_projected_without_mutating_contract(self):
        for schema in SCHEMAS:
            with self.subTest(schema=schema.get("title")):
                before = copy.deepcopy(schema)
                projected = display_schema(schema)
                self.assertEqual(schema, before)
                self.compare_schema(before, projected)

    def compare_schema(self, original, projected):
        if isinstance(original, dict):
            types = original.get(TYPE)
            is_nullable = isinstance(types, (list, tuple)) and len(types) == 2 and types.count(NULL) == 1
            for key, value in original.items():
                if key == TYPE and is_nullable:
                    self.assertIn(projected[key], (OBJECT, NUMBER, BOOLEAN, STRING, INTEGER))
                    self.assertIn(projected[key], types)
                    self.assertIs(projected[NULLABLE], True)
                else:
                    self.compare_schema(value, projected[key])
        elif isinstance(original, (list, tuple)):
            self.assertEqual(len(original), len(projected))
            for left, right in zip(original, projected):
                self.compare_schema(left, right)
        else:
            self.assertEqual(original, projected)
