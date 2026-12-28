"""Verify native binding selection without importing the other OS's binary modules."""
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from bridge.gazebo import binding_candidates, _binding_package

MAC = "darwin"
LINUX = "linux"
NODE = "Node"
MESSAGE = "BatteryState"
HARMONIC_MSGS = ("gz.msgs10",)
HARMONIC_TRANSPORT = ("gz.transport13",)
JETTY_MSGS = ("gz.msgs12", "gz.msgs")
JETTY_TRANSPORT = ("gz.transport15", "gz.transport")
IMPORTER = "bridge.gazebo.import_module"
BROKEN_DEPENDENCY = "native_dependency"
UNKNOWN_SYMBOL = "UnknownMessage"


class GazeboBindingsTest(unittest.TestCase):
    def test_collection_selection(self):
        self.assertEqual(binding_candidates(MAC, NODE), HARMONIC_TRANSPORT)
        self.assertEqual(binding_candidates(MAC, MESSAGE), HARMONIC_MSGS)
        self.assertEqual(binding_candidates(LINUX, NODE), JETTY_TRANSPORT)
        self.assertEqual(binding_candidates(LINUX, MESSAGE), JETTY_MSGS)
        with self.assertRaises(AttributeError):
            binding_candidates(LINUX, UNKNOWN_SYMBOL)

    def test_jetty_alias_is_used_only_if_versioned_package_is_missing(self):
        fallback = SimpleNamespace(__name__=JETTY_MSGS[1])
        _binding_package.cache_clear()
        self.addCleanup(_binding_package.cache_clear)
        with patch(IMPORTER, side_effect=[ModuleNotFoundError(name=JETTY_MSGS[0]), fallback]) as importer:
            self.assertIs(_binding_package(JETTY_MSGS), fallback)
            self.assertEqual(importer.call_count, 2)

    def test_broken_native_dependency_is_not_silently_hidden(self):
        _binding_package.cache_clear()
        self.addCleanup(_binding_package.cache_clear)
        with patch(IMPORTER, side_effect=ModuleNotFoundError(name=BROKEN_DEPENDENCY)) as importer:
            with self.assertRaises(ModuleNotFoundError) as error:
                _binding_package(JETTY_TRANSPORT)
            self.assertEqual(error.exception.name, BROKEN_DEPENDENCY)
            self.assertEqual(importer.call_count, 1)
