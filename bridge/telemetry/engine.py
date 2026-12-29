from functools import partial

import foxglove
from bridge.recording.session import record_event
from bridge.visualization.schema import display_schema

from bridge.gazebo import Double, Model

from bridge import NS_PER_SECOND, SIM_TIME_FIELD, STATUS_FIELD, SUBSCRIPTION_ERROR
from bridge.engine import ENGINES, VELOCITY_FRESH_LIMIT_NS, ZERO_SPEED_RAD_S
from bridge.engine.state import EngineState, classify_state
from bridge.simulation import AGE_FIELD, FRESH_FIELD, NS_PER_MS
from bridge.telemetry import (
    ACTUAL_FIELD, AXIS_FIELD, ENGINE_BY_JOINT,
    ENGINE_JOINT_STATE_TOPIC, ENGINE_STATE_SCHEMA,
    ENGINE_STATE_TOPICS, ENGINE_THRUST_TOPICS,
    HEADER_FIELD, REQUESTED_FIELD, STAMP_FIELD,
    THRUST_AGE_FIELD, THRUST_FIELD, VELOCITY_FIELD,
)


class EngineTelemetry:
    def __init__(self, controller):
        self._controller = controller
        self._states = {engine: EngineState() for engine in ENGINES}
        self._channels = {
            engine: foxglove.Channel(topic, schema=display_schema(ENGINE_STATE_SCHEMA))
            for engine, topic in ENGINE_STATE_TOPICS.items()
        }

    def subscribe(self, node):
        for engine, topic in ENGINE_THRUST_TOPICS.items():
            callback = partial(self._on_thrust, engine=engine)

            if not node.subscribe(Double, topic, callback):
                raise RuntimeError(SUBSCRIPTION_ERROR.format(topic=topic))

        if not node.subscribe(Model, ENGINE_JOINT_STATE_TOPIC, self._on_joint_state):
            raise RuntimeError(SUBSCRIPTION_ERROR.format(topic=ENGINE_JOINT_STATE_TOPIC))

    def _on_thrust(self, msg, *, engine):
        self._states[engine].update_thrust(msg.data)

    def _on_joint_state(self, msg):
        sim_ns = None

        if msg.HasField(HEADER_FIELD) and msg.header.HasField(STAMP_FIELD):
            stamp = msg.header.stamp
            sim_ns = stamp.sec * NS_PER_SECOND + stamp.nsec

        for joint in msg.joint:
            engine = ENGINE_BY_JOINT.get(joint.name)

            if engine is not None and joint.HasField(AXIS_FIELD):
                self._states[engine].update_velocity(joint.axis1.velocity, sim_ns)

    def snapshot(self):
        states = {}
        for engine in ENGINES:
            requested, changed_ns = self._controller.requested_state(engine)
            snapshot = self._states[engine].snapshot()

            velocity = snapshot.velocity
            thrust = snapshot.thrust

            age_ns = snapshot.captured_ns - velocity.received_ns if velocity else None
            fresh = age_ns is not None and age_ns <= VELOCITY_FRESH_LIMIT_NS

            thrust_age_ns = snapshot.captured_ns - thrust.received_ns if thrust else None

            data = {
                REQUESTED_FIELD: requested,
                ACTUAL_FIELD: abs(velocity.value) > ZERO_SPEED_RAD_S if fresh else None,
                STATUS_FIELD: classify_state(snapshot, requested, changed_ns),
                THRUST_FIELD: thrust.value if thrust else None,
                VELOCITY_FIELD: velocity.value if fresh else None,
                AGE_FIELD: age_ns // NS_PER_MS if age_ns is not None else None,
                THRUST_AGE_FIELD: thrust_age_ns // NS_PER_MS if thrust_age_ns is not None else None,
                FRESH_FIELD: fresh,
                SIM_TIME_FIELD: velocity.sim_ns / NS_PER_SECOND
                if velocity and velocity.sim_ns is not None else None,
            }

            states[engine] = data
        return states

    def publish(self):
        for engine, data in self.snapshot().items():
            self._channels[engine].log(data)
            record_event(ENGINE_STATE_TOPICS[engine], data)
