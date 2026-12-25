"""Read the current recording without stopping the simulator or sending commands."""

import argparse
import json
from pathlib import Path

from bridge import SIM_TIME_FIELD
from bridge.environment import (
    EVENTS_TOPIC, FACTORS_FIELD, STATE_TOPIC, TARGET_FIELD, WAVES,
    WAVE_ACK_TOPIC, WAVE_CONSUMER, WAVE_LEFT, WAVE_RIGHT, WAVE_RENDERER,
    WAVE_VERSION, OPERATION_ID_FIELD, HEIGHT_FIELD, PERIOD_FIELD, DIRECTION_FIELD,
    WAVE_GAIN, WAVE_POINT_HEIGHT,
)
from bridge.metrics import METRICS_TOPIC
from bridge.recording import BAD_FILE, PAYLOAD, RECV_NS, TOPIC
from bridge.recording.validation import journal_events
from bridge.simulation import SIM_STATE_TOPIC

RECORDS = Path('run/recordings')
EXTENSION = '*.mcap'
CONSUMERS = (WAVE_LEFT, WAVE_RIGHT, WAVE_RENDERER)
SHARED_FIELDS = (WAVE_VERSION, OPERATION_ID_FIELD, HEIGHT_FIELD, PERIOD_FIELD, DIRECTION_FIELD, WAVE_GAIN)
TOPICS = (STATE_TOPIC, METRICS_TOPIC, SIM_STATE_TOPIC)


def inspect_recording(path):
    latest, acks, events = {}, {}, []
    last_ns = 0
    try:
        for entry in journal_events(path):
            last_ns = entry[RECV_NS]
            topic, data = entry[TOPIC], entry[PAYLOAD]
            if topic in TOPICS:
                latest[topic] = data
            elif topic == WAVE_ACK_TOPIC and data[WAVE_CONSUMER] in CONSUMERS:
                acks[data[WAVE_CONSUMER]] = (entry[RECV_NS], data)
            elif topic == EVENTS_TOPIC and data.get(TARGET_FIELD) == WAVES:
                events.append(data)
    except ValueError as exc:
        # An active, unclosed MCAP has no footer and can end in a partial record.
        if str(exc) != BAD_FILE or not latest:
            raise
    return {
        'recording': str(path),
        'simulation': latest.get(SIM_STATE_TOPIC),
        'waves': latest.get(STATE_TOPIC, {}).get(FACTORS_FIELD, {}).get(WAVES),
        'consumer_acks': {consumer: {'age_ms': (last_ns - stamp) / 1e6, **data}
                          for consumer, (stamp, data) in acks.items()},
        'same_field': len(acks) == len(CONSUMERS) and len({tuple(data.get(key) for key in SHARED_FIELDS)
                                                         for _, data in acks.values()}) == 1,
        'wave_events': events[-6:],
        'metrics': latest.get(METRICS_TOPIC),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('recording', nargs='?', type=Path)
    args = parser.parse_args()
    path = args.recording or max(RECORDS.glob(EXTENSION), key=lambda p: p.stat().st_mtime)
    print(json.dumps(inspect_recording(path), indent=2, ensure_ascii=False))


if __name__ == '__main__':
    main()
