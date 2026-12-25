import argparse
import json
import struct
from collections import Counter
from pathlib import Path

from bridge import MAIN_MODULE, SIM_TIME_FIELD
from bridge.metrics import METRICS_TOPIC, VALID_FIELD
from bridge.recording import (
    ACTION_READY, ANALYSIS_READY, BAD_FILE, BAD_RECV, BAD_SEQUENCE, BAD_VERSION,
    CHANNEL_HEADER, COMMAND, COMPLETE, COUNTS, END, ENGINE_EVENTS_TOPIC, EPISODE_ID,
    EPISODES, EPISODES_FILE, FILE, FILES, FIRST_NS, FORMAT, FORMAT_VERSION, INCOMPLETE,
    JOURNAL_TOPIC, JSON_SUFFIX, KIND, LAST_NS, MAX_RECORD_BYTES, MCAP_CHANNEL,
    MCAP_DATA_END, MCAP_FOOTER, MCAP_MAGIC, MCAP_MESSAGE, MESSAGE_HEADER, METADATA,
    MISSING_END, MISSING_START, MULTIPLE_PATHS, NO_METRICS, NO_WORLD, OPERATOR, OPERATOR_COMMANDS,
    OUTPUT_ARG, PATHS_ARG, PAYLOAD, REASONS, RECV_NS, RECORD_HEADER, SCENARIO_ID,
    SEQ, SESSION_ID, SIM_START, SIM_END, SOURCE, START, TOPIC, UTF8, VALIDATION_DESCRIPTION, VARIANT,
    WORLD_ROLLBACK, READ_BYTES,
)
from bridge.simulation import SIM_STATE_TOPIC


def read_exact(stream, size):
    data = stream.read(size)
    if len(data) != size:
        raise ValueError(BAD_FILE)
    return data


def journal_events(path):
    channels = {}
    seen_data_end = False
    with path.open(READ_BYTES) as stream:
        if read_exact(stream, len(MCAP_MAGIC)) != MCAP_MAGIC:
            raise ValueError(BAD_FILE)
        while True:
            opcode, size = struct.unpack(RECORD_HEADER, read_exact(stream, struct.calcsize(RECORD_HEADER)))
            if size > MAX_RECORD_BYTES:
                raise ValueError(BAD_FILE)
            data = read_exact(stream, size)
            if opcode == MCAP_CHANNEL:
                channel, _, length = struct.unpack_from(CHANNEL_HEADER, data)
                start = struct.calcsize(CHANNEL_HEADER)
                if start + length > len(data):
                    raise ValueError(BAD_FILE)
                channels[channel] = data[start:start + length].decode(UTF8)
            elif opcode == MCAP_MESSAGE:
                channel, _, _, _ = struct.unpack_from(MESSAGE_HEADER, data)
                if channels.get(channel) == JOURNAL_TOPIC:
                    yield json.loads(data[struct.calcsize(MESSAGE_HEADER):])
            elif opcode == MCAP_DATA_END:
                if size != 4:
                    raise ValueError(BAD_FILE)
                seen_data_end = True
            elif opcode == MCAP_FOOTER:
                if (size != 20 or not seen_data_end or read_exact(stream, len(MCAP_MAGIC)) != MCAP_MAGIC
                        or stream.read(1)):
                    raise ValueError(BAD_FILE)
                return


def episode_summary(events, extra_reasons=()):
    first, last = events[0], events[-1]
    reasons = set(extra_reasons)
    counts = Counter(event[TOPIC] for event in events)
    if first[KIND] != START or sum(event[KIND] == START for event in events) != 1:
        reasons.add(MISSING_START)
    if last[KIND] != END or sum(event[KIND] == END for event in events) != 1:
        reasons.add(MISSING_END)
    elif not last[PAYLOAD].get(COMPLETE):
        reasons.add(INCOMPLETE)
    if any(event[FORMAT] != FORMAT_VERSION for event in events):
        reasons.add(BAD_VERSION)
    if any(b[SEQ] != a[SEQ] + 1 for a, b in zip(events, events[1:])):
        reasons.add(BAD_SEQUENCE)
    if any(b[RECV_NS] < a[RECV_NS] for a, b in zip(events, events[1:])):
        reasons.add(BAD_RECV)
    times = [event[SIM_TIME_FIELD] for event in events if event[TOPIC] == SIM_STATE_TOPIC
             and event[SIM_TIME_FIELD] is not None]
    if not times:
        reasons.add(NO_WORLD)
    if any(b < a for a, b in zip(times, times[1:])):
        reasons.add(WORLD_ROLLBACK)
    if not any(event[TOPIC] == METRICS_TOPIC and event[PAYLOAD].get(VALID_FIELD) is True for event in events):
        reasons.add(NO_METRICS)
    commands = sum(event[TOPIC] == ENGINE_EVENTS_TOPIC and event[KIND] == COMMAND
                   and event[PAYLOAD].get(SOURCE) == OPERATOR for event in events)
    metadata = first[PAYLOAD].get(METADATA, {})
    return {SESSION_ID: first[SESSION_ID], EPISODE_ID: first[EPISODE_ID],
            SCENARIO_ID: metadata.get(SCENARIO_ID), VARIANT: metadata.get(VARIANT),
            FORMAT: first[FORMAT], FIRST_NS: first[RECV_NS], LAST_NS: last[RECV_NS],
            SIM_START: times[0] if times else None, SIM_END: times[-1] if times else None,
            COUNTS: dict(sorted(counts.items())), OPERATOR_COMMANDS: commands,
            COMPLETE: not (reasons - {NO_WORLD, NO_METRICS}),
            ANALYSIS_READY: not reasons, ACTION_READY: not reasons and commands > 0,
            REASONS: sorted(reasons)}


def validate_file(path):
    path = Path(path)
    groups = {}
    previous_seq = 0
    file_reasons = set()
    try:
        for event in journal_events(path):
            if event[SEQ] != previous_seq + 1:
                file_reasons.add(BAD_SEQUENCE)
            previous_seq = event[SEQ]
            groups.setdefault(event[EPISODE_ID], []).append(event)
    except (OSError, ValueError, TypeError, KeyError, struct.error):
        file_reasons.add(BAD_FILE)
    summaries = []
    for events in groups.values():
        try:
            summaries.append(episode_summary(events, file_reasons))
        except (ValueError, KeyError, TypeError):
            file_reasons.add(BAD_FILE)
    if not summaries:
        file_reasons.add(MISSING_START)
    return {FILE: path.name, EPISODES: summaries, REASONS: sorted(file_reasons)}


def validate(paths):
    return {FORMAT: FORMAT_VERSION, FILES: [validate_file(path) for path in sorted(map(Path, paths))]}


def main():
    parser = argparse.ArgumentParser(description=VALIDATION_DESCRIPTION)
    parser.add_argument(PATHS_ARG, nargs=MULTIPLE_PATHS, type=Path)
    parser.add_argument(OUTPUT_ARG, type=Path)
    args = parser.parse_args()
    output = args.output or args.paths[0].parent / EPISODES_FILE
    report = validate(args.paths)
    output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + JSON_SUFFIX, encoding=UTF8)
    print(output)


if __name__ == MAIN_MODULE:
    main()
