from time import monotonic_ns

import foxglove
from bridge.recording.session import record_event
from bridge.visualization.schema import display_schema

from bridge.environment import (
    EVENTS_SCHEMA, EVENTS_TOPIC,
    STATE_PUBLISH_INTERVAL_NS, STATE_SCHEMA, STATE_TOPIC,
)


class EnvironmentTelemetry:
    def __init__(self, controller, *, clock_ns=monotonic_ns):
        self._controller = controller
        self._clock_ns = clock_ns
        self._next_state_ns = clock_ns()

        self._state_channel = foxglove.Channel(STATE_TOPIC, schema=display_schema(STATE_SCHEMA))
        self._events_channel = foxglove.Channel(EVENTS_TOPIC, schema=display_schema(EVENTS_SCHEMA))

    def publish_events(self):
        for event in self._controller.drain_events():
            self._events_channel.log(event)

    def publish(self):
        now_ns = self._clock_ns()

        if now_ns >= self._next_state_ns:
            snapshot = self._controller.snapshot()
            self._state_channel.log(snapshot)
            record_event(STATE_TOPIC, snapshot)
            self._next_state_ns += STATE_PUBLISH_INTERVAL_NS

            if self._next_state_ns <= now_ns:
                self._next_state_ns = now_ns + STATE_PUBLISH_INTERVAL_NS

        self.publish_events()
