"""Resolve the native message and transport bindings for the installed Gazebo collection."""
import sys
from functools import cache
from importlib import import_module

DARWIN = "darwin"
LINUX = "linux"
NODE = "Node"
DOT = "."
HARMONIC_MSGS = ("gz.msgs10",)
HARMONIC_TRANSPORT = ("gz.transport13",)
# Jetty's documented Python namespaces are versionless. Accept the explicit
# major-version paths too when the distribution exposes them.
JETTY_MSGS = ("gz.msgs12", "gz.msgs")
JETTY_TRANSPORT = ("gz.transport15", "gz.transport")
COLLECTIONS = {
    DARWIN: (HARMONIC_MSGS, HARMONIC_TRANSPORT),
    LINUX: (JETTY_MSGS, JETTY_TRANSPORT),
}
MESSAGE_MODULES = {
    "Any": "any_pb2",
    "BatteryState": "battery_state_pb2",
    "Boolean": "boolean_pb2",
    "Double": "double_pb2",
    "Empty": "empty_pb2",
    "Light": "light_pb2",
    "Model": "model_pb2",
    "Param": "param_pb2",
    "Pose_V": "pose_v_pb2",
    "Scene": "scene_pb2",
    "StringMsg": "stringmsg_pb2",
    "Vector3d": "vector3d_pb2",
    "Wind": "wind_pb2",
    "WorldControl": "world_control_pb2",
    "WorldStatistics": "world_stats_pb2",
}
MISSING_BINDINGS = "Gazebo Python bindings not found: {}"


def binding_candidates(platform, name):
    messages, transport = COLLECTIONS[platform]
    if name == NODE:
        return transport
    if name not in MESSAGE_MODULES:
        raise AttributeError(name)
    return messages


@cache
def _binding_package(candidates):
    for package in candidates:
        try:
            return import_module(package)
        except ModuleNotFoundError as error:
            # Fall back only if the package itself is absent, not if an
            # installed binding fails because one of its dependencies is broken.
            if not error.name or not (package == error.name or package.startswith(error.name + DOT)):
                raise
    raise ModuleNotFoundError(MISSING_BINDINGS.format(candidates))


def __getattr__(name):
    # Resolve on first import: message-only consumers do not initialize the
    # transport extension before their process sets its own GZ_PARTITION.
    package = _binding_package(binding_candidates(sys.platform, name))
    if name == NODE:
        return getattr(package, name)
    module = import_module(DOT.join((package.__name__, MESSAGE_MODULES[name])))
    return getattr(module, name)
