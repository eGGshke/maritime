import math
import unittest
from unittest.mock import Mock

from gz.msgs10.any_pb2 import Any
from gz.msgs10.param_pb2 import Param

from bridge.environment.adapter import EnvironmentOperation
from bridge.environment.state import EnvironmentState
from bridge.environment.waves import WavesAdapter


def message(rev, consumer=None, op="op"):
    msg = Param()
    fields = {"version": rev, "operation_id": op, "height_m": 2., "period": 5.,
              "direction": math.pi / 2, "baseline_height_m": 0.5, "baseline_period_s": 5.,
              "baseline_direction_rad": 0., "reply_operation_id": op, "reply_status": "applied"}
    if consumer:
        fields["consumer"] = consumer
    for key, value in fields.items():
        item = msg.params[key]
        if isinstance(value, str):
            item.type, item.string_value = Any.STRING, value
        elif isinstance(value, int):
            item.type, item.int_value = Any.INT32, value
        else:
            item.type, item.double_value = Any.DOUBLE, value
    return msg


class EnvironmentWavesTest(unittest.TestCase):
    def test_confirmation_requires_both_hulls_and_renderer(self):
        clock = Mock(return_value=0)
        state = EnvironmentState("session", clock_ns=clock)
        adapter = WavesAdapter(Mock(), state, clock_ns=clock, log=Mock())
        op = EnvironmentOperation(1, "waves", "set", {"height_m": 2., "period_s": 5.,
                                  "direction_deg": 90.}, 0, 3_000_000_000, "op")
        adapter.start(op)
        adapter.on_parameters(message(2))
        adapter.on_physics(message(2, "left"))
        adapter.on_physics(message(1, "right"))
        adapter.on_visual(message(2, "visual"))
        self.assertIsNone(adapter.poll("op"))
        adapter.on_physics(message(2, "right"))
        self.assertEqual(adapter.poll("op").status, "confirmed")
        adapter.close()
