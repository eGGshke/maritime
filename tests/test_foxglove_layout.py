"""Проверки единой раскладки оператора без запуска Foxglove."""

import json
from pathlib import Path
import unittest
from collections import Counter

LAYOUT_FILE = Path(__file__).resolve().parents[1] / 'foxglove' / 'WAM-V.json'
TAB_TITLES = ('Симуляция', 'Двигатели', 'Движение', 'Батарея', 'Ветер, м/с ENU',
              'Течение, м/с ENU', 'Волны, м / с / °', 'Освещение, доля RGB', 'Дрейф и качка', 'P008 — модули')
ENV_SERVICE = '/sim/environment/control'
ENGINE_SERVICE = '/wamv/engine/control'
ENV_TARGETS = ('wind', 'current', 'waves', 'light')
ENGINES = ('left', 'right')
ENV_ACTIONS = ('set', 'reset')
ENGINE_ACTIONS = ('start', 'stop')
PRESET_FIELDS = {'wind': {'east_mps', 'north_mps'}, 'current': {'east_mps', 'north_mps'},
                 'waves': {'height_m', 'period_s', 'direction_deg'}, 'light': {'diffuse_scale'}}
WAVE_ACK = '/sim/environment/wave_ack'
SIM_STATE = '/sim/state'
P008_TOPICS = ('/p008/rudder/encoder', '/p008/modules/state', '/p008/radar/scan')


class FoxgloveLayoutTest(unittest.TestCase):
    def setUp(self):
        self.layout = json.loads(LAYOUT_FILE.read_text())
        self.configs = self.layout['configById']

    def test_all_panels_reachable_once(self):
        found = []

        def visit(layout):
            if isinstance(layout, str):
                self.assertIn(layout, self.configs)
                self.assertNotIn(layout, found)
                found.append(layout)
                if layout.startswith('Tab!'):
                    for tab in self.configs[layout]['tabs']:
                        visit(tab['layout'])
            else:
                self.assertIn(layout['direction'], ('row', 'column'))
                visit(layout['first'])
                visit(layout['second'])

        visit(self.layout['layout'])
        self.assertCountEqual(found, self.configs)
        tabs = self.configs[self.layout['layout']]['tabs']
        self.assertEqual(tuple(tab['title'] for tab in tabs), TAB_TITLES)
        self.assertTrue(self.layout['userNodes'])
        topics = Counter(config.get('topicPath') for config in self.configs.values())
        self.assertEqual(topics[SIM_STATE], 1)
        self.assertEqual(topics[WAVE_ACK], 1)
        for topic in P008_TOPICS:
            self.assertEqual(topics[topic], 1)

    def test_all_service_presets_preserved(self):
        env, engine = [], []
        for config in self.configs.values():
            if config.get('serviceName') not in (ENV_SERVICE, ENGINE_SERVICE):
                continue
            payload = json.loads(config['requestPayload'])
            action = payload['action']
            if config['serviceName'] == ENV_SERVICE:
                target = payload['target']
                env.append((target, action))
                if action == 'set':
                    self.assertEqual(set(payload['values']), PRESET_FIELDS[target])
                else:
                    self.assertNotIn('values', payload)
            else:
                engine.append((payload['engine'], action))
        self.assertCountEqual(env, [(target, action) for target in ENV_TARGETS for action in ENV_ACTIONS])
        self.assertCountEqual(engine, [(side, action) for side in ENGINES for action in ENGINE_ACTIONS])


if __name__ == '__main__':
    unittest.main()
