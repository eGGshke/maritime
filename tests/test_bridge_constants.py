import ast
import json
import unittest
from pathlib import Path

from bridge.simulation.control_service import create_control_service, handle_control_request


ROOT = Path(__file__).resolve().parents[1]
ENTRYPOINT = ROOT / "bridge.py"
MODULES = ROOT / "bridge"
PYTHON_FILES = "*.py"
PACKAGE_INIT = "__init__.py"
JSON_ENCODING = "json"
SCHEMA_ENCODING = "jsonschema"
SERVICE = "/sim/control"
SERVICE_TYPE = "SimControl"
REQUEST = "SimRequest", "action", ["ping", "pause", "step_125", "play"]
RESPONSE = "SimReply", "result", [
    "pong", "invalid", "stale", "busy", "pause_required", "accepted", "rejected", "unknown",
]
SCHEMA_TYPE = "type"
OBJECT_TYPE = "object"
PROPERTIES = "properties"
STRING_ENUM = "enum"
STRING_TYPE = "string"
REQUIRED = "required"
EXTRA_FIELDS = "additionalProperties"


class BridgeConstantsTest(unittest.TestCase):
    def test_constants_only_in_package_initializers(self):
        for path in [ENTRYPOINT, *sorted(MODULES.rglob(PYTHON_FILES))]:
            with self.subTest(module=path.relative_to(ROOT)):
                tree = ast.parse(path.read_bytes(), filename=str(path))
                allowed = set()
                for stmt in tree.body:
                    if isinstance(stmt, (ast.Assign, ast.AnnAssign)):
                        targets = stmt.targets if isinstance(stmt, ast.Assign) else [stmt.target]
                        if all(isinstance(t, ast.Name) and t.id.isupper() for t in targets):
                            self.assertEqual(path.name, PACKAGE_INIT, ast.unparse(stmt))
                            allowed.update(ast.walk(stmt))
                # Строки документации не участвуют в логике моста.
                for node in ast.walk(tree):
                    if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                        if ast.get_docstring(node) is not None:
                            allowed.add(node.body[0].value)
                lines = sorted({n.lineno for n in ast.walk(tree) if n not in allowed
                                and isinstance(n, ast.Constant) and isinstance(n.value, str)})
                self.assertEqual(lines, [])

    def test_control_schema_is_unchanged(self):
        service = create_control_service(handle_control_request)
        self.assertEqual((service.name, service.schema.name), (SERVICE, SERVICE_TYPE))
        for message, (name, field, values) in (
            (service.schema.request, REQUEST), (service.schema.response, RESPONSE)
        ):
            self.assertEqual(message.encoding, JSON_ENCODING)
            self.assertEqual(message.schema.encoding, SCHEMA_ENCODING)
            self.assertEqual(message.schema.name, name)
            self.assertEqual(json.loads(message.schema.data), {
                SCHEMA_TYPE: OBJECT_TYPE,
                PROPERTIES: {field: {SCHEMA_TYPE: STRING_TYPE, STRING_ENUM: values}},
                REQUIRED: [field],
                EXTRA_FIELDS: False,
            })
