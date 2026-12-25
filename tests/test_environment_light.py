import unittest
from unittest.mock import Mock, patch

from gz.msgs10.boolean_pb2 import Boolean
from gz.msgs10.light_pb2 import Light
from gz.msgs10.scene_pb2 import Scene

from bridge.environment.light import apply_light, scaled_light, light_scale


class EnvironmentLightTest(unittest.TestCase):
    def test_scale_from_baseline_preserves_other_fields(self):
        source = Light(name="sun")
        source.diffuse.r = source.diffuse.g = source.diffuse.b = .8
        source.diffuse.a = .9
        source.specular.r = .2
        source.direction.z = -1
        half = scaled_light(source, (.8, .8, .8), .5)
        again = scaled_light(half, (.8, .8, .8), .5)
        self.assertEqual(half, again)
        self.assertEqual(half.specular, source.specular)
        self.assertEqual(half.direction, source.direction)
        self.assertEqual(half.diffuse.a, source.diffuse.a)
        self.assertAlmostEqual(light_scale(half, (.8, .8, .8)), .5)

    def test_requires_readback(self):
        sun = Light(name="sun")
        sun.diffuse.r = sun.diffuse.g = sun.diffuse.b = .8
        half = scaled_light(sun, (.8, .8, .8), .5)
        node = Mock()
        node.request.side_effect = [(True, Scene(light=[sun])), (True, Boolean(data=True)),
                                    (True, Scene(light=[half]))]
        with patch("bridge.environment.light.sleep"):
            result = apply_light(node, "op", .5, (.8, .8, .8))
        self.assertEqual(result.status, "confirmed")
        node.request.side_effect = [(True, Scene(light=[sun])), (True, Boolean(data=True)),
                                    (False, Scene())]
        with patch("bridge.environment.light.sleep"):
            result = apply_light(node, "op", .5, (.8, .8, .8))
        self.assertEqual(result.status, "unverified")
