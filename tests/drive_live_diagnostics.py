"""Read recent drive telemetry and estimate the configured steady-state speed."""

import argparse
import json
import math
from collections import defaultdict, deque
from pathlib import Path
from xml.etree.ElementTree import parse

from bridge import NS_PER_SECOND, SIM_TIME_FIELD
from bridge.environment import FACTORS_FIELD, STATE_TOPIC, WIND, CURRENT
from bridge.metrics import METRICS_TOPIC
from bridge.recording import BAD_FILE, PAYLOAD, RECV_NS, TOPIC
from bridge.recording.validation import journal_events
from bridge.simulation import SIM_STATE_TOPIC
from bridge.telemetry import (
    ENGINE_STATE_TOPICS, FOXGLOVE_BATTERY_TOPIC, FOXGLOVE_POSE_TOPIC,
    THRUST_FIELD, VELOCITY_FIELD, X_FIELD, Y_FIELD,
)
from tests.wavefield_live_diagnostics import RECORDS, EXTENSION

ROOT = Path(__file__).resolve().parents[1]
MODEL = ROOT / 'sim/models/wam-v/model.sdf'
WORLD = ROOT / 'sim/worlds/sydney_regatta.sdf'
WINDOW_SECONDS = 30
TOPICS = (SIM_STATE_TOPIC, FOXGLOVE_POSE_TOPIC, FOXGLOVE_BATTERY_TOPIC,
          STATE_TOPIC, METRICS_TOPIC, *ENGINE_STATE_TOPICS.values())


def steady_speed(thrust, linear, quadratic):
    return 2 * thrust / (linear + math.sqrt(linear**2 + 4 * quadratic * thrust))


def diagnose(path):
    recent = defaultdict(deque)
    last_ns = 0
    try:
        for event in journal_events(path):
            last_ns = event[RECV_NS]
            topic = event[TOPIC]
            if topic in TOPICS:
                recent[topic].append((last_ns, event[PAYLOAD]))
                while recent[topic][0][0] < last_ns - WINDOW_SECONDS * NS_PER_SECOND:
                    recent[topic].popleft()
    except ValueError as exc:
        if str(exc) != BAD_FILE or not recent:
            raise

    poses = recent[FOXGLOVE_POSE_TOPIC]
    n0, p0 = poses[0]
    n1, p1 = poses[-1]
    dt = p1[SIM_TIME_FIELD] - p0[SIM_TIME_FIELD]
    distance = math.hypot(p1[X_FIELD] - p0[X_FIELD], p1[Y_FIELD] - p0[Y_FIELD])
    latest = {topic: samples[-1][1] for topic, samples in recent.items() if samples}
    engines = {side: latest[topic] for side, topic in ENGINE_STATE_TOPICS.items()}
    thrust = sum(state[THRUST_FIELD] or 0.0 for state in engines.values())
    model = parse(MODEL)
    hydro = model.find('model/plugin[@name="gz::sim::systems::Hydrodynamics"]')
    linear = abs(float(hydro.findtext('xU')))
    # Gazebo Sim 8 reads xUabsU; xAbsU is a legacy spelling, not an active coefficient.
    quadratic = abs(float(hydro.findtext('xUabsU', '0')))
    intended_quadratic = abs(float(hydro.findtext('xUabsU', hydro.findtext('xAbsU', '0'))))
    mass = float(model.findtext('model/link[@name="base_link"]/inertial/mass'))
    wind = parse(WORLD).find('world/plugin[@name="gz::sim::systems::WindEffects"]')
    wind_factor = float(wind.findtext('force_approximation_scaling_factor'))
    factors = latest.get(STATE_TOPIC, {}).get(FACTORS_FIELD, {})
    return {
        'recording': str(path), 'window_sim_s': dt, 'window_wall_s': (n1 - n0) / NS_PER_SECOND,
        'real_time_factor': dt * NS_PER_SECOND / (n1 - n0) if n1 > n0 else None,
        'displacement_m': distance, 'mean_speed_mps': distance / dt if dt > 0 else None,
        'engines': {side: {**state, 'rpm': (state[VELOCITY_FIELD] or 0) * 60 / (2 * math.pi)}
                    for side, state in engines.items()},
        'engine_command_values': {side: sorted({sample[THRUST_FIELD] for _, sample in recent[topic]
                                               if sample[THRUST_FIELD] is not None})
                                  for side, topic in ENGINE_STATE_TOPICS.items()},
        'sim': latest.get(SIM_STATE_TOPIC), 'battery': latest.get(FOXGLOVE_BATTERY_TOPIC),
        'wind': factors.get(WIND), 'current': factors.get(CURRENT),
        'estimate': {'linear_water_drag': linear, 'quadratic_water_drag': quadratic,
                     'intended_quadratic_water_drag': intended_quadratic,
                     'wind_enabled_link_mass_kg': mass, 'wind_factor': wind_factor,
                     'speed_water_drag_only_mps': steady_speed(thrust, linear, quadratic),
                     'speed_water_and_wind_drag_mps': steady_speed(thrust, linear + mass * wind_factor, quadratic),
                     'speed_corrected_water_drag_only_mps': steady_speed(thrust, linear, intended_quadratic)},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('recording', nargs='?', type=Path)
    args = parser.parse_args()
    path = args.recording or max(RECORDS.glob(EXTENSION), key=lambda p: p.stat().st_mtime)
    print(json.dumps(diagnose(path), indent=2, ensure_ascii=False))


if __name__ == '__main__':
    main()
