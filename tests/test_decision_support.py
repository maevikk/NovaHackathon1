from __future__ import annotations
import copy
import json
import unittest
from pathlib import Path
from backend.analysis import decision_support, answer_question, kpi_passport, compare_many
from backend.engine import simulate

ROOT = Path(__file__).parents[1]
BASE = json.loads((ROOT / 'data/venio_factory.json').read_text('utf-8'))


def catalog():
    h1 = copy.deepcopy(BASE)
    h1['settings']['transport_batch'] = 1
    h2 = copy.deepcopy(BASE)
    next(n for n in h2['nodes'] if n['id'] == 'o8')['cycle_s'] = 120
    return {'batch_one': h1, 'operation8_120': h2}


class DecisionSupportTests(unittest.TestCase):
    def test_findings_have_stable_rule_ids_conditions_and_limits(self):
        data = decision_support(BASE, scenarios=catalog())
        self.assertIn('TAKT-001', {f['rule_id'] for f in data['findings']})
        self.assertIn('BOT-001', {f['rule_id'] for f in data['findings']})
        self.assertTrue(all(f['condition'] and f['indicators'] is not None and f['limitations'] for f in data['findings']))

    def test_recommendations_link_only_to_available_independent_scenarios(self):
        data = decision_support(BASE, baseline=BASE, scenarios=catalog())
        links = {r['scenario_id'] for r in data['recommendations'] if r['scenario_id']}
        self.assertEqual(links, {'batch_one', 'operation8_120'})
        h1 = catalog()['batch_one']
        self.assertEqual(next(n for n in h1['nodes'] if n['id'] == 'o8')['cycle_s'], 171)
        self.assertEqual(BASE['settings']['transport_batch'], 2)

    def test_question_classifier_uses_current_model_values(self):
        answer = answer_question('Почему эта операция является узким местом?', BASE)
        self.assertTrue(answer['recognized'])
        self.assertEqual(answer['intent'], 'bottleneck')
        self.assertIn('171 с', answer['answer'])
        self.assertIn('120 с/ед.', answer['answer'])

    def test_unknown_question_is_not_guessed(self):
        answer = answer_question('Какая погода завтра?', BASE)
        self.assertFalse(answer['recognized'])
        self.assertIn('не распознала', answer['answer'])

    def test_scenario_question_compares_only_given_catalog(self):
        answer = answer_question('Какой сценарий показывает лучший выпуск?', BASE,
                                 baseline=BASE, scenarios=catalog())
        self.assertTrue(answer['recognized'])
        self.assertIn('batch_one', answer['answer'])
        self.assertIn('не доказательство', answer['answer'])

    def test_scenario_cycle_question_uses_bottleneck_load_metric(self):
        answer = answer_question('Какой сценарий показывает лучшее время цикла?', BASE,
                                 baseline=BASE, scenarios=catalog())
        self.assertTrue(answer['recognized'])
        self.assertEqual(answer['intent'], 'scenario_cycle_comparison')
        self.assertIn('cycle_s / workers', answer['answer'])
        self.assertIn('не подтверждённый производственный эффект', answer['answer'])

    def test_kpi_passport_contains_intermediate_steps(self):
        passport = kpi_passport(BASE, simulate(BASE), 'throughput_units_hour')
        self.assertEqual(passport['availability'], 'available')
        self.assertTrue(passport['intermediate_steps'])
        self.assertIn('Длительность смены', passport['intermediate_steps'][0]['label'])

    def test_bottleneck_migration_is_flagged_in_scenario_comparison(self):
        h2 = copy.deepcopy(BASE)
        next(n for n in h2['nodes'] if n['id'] == 'o8')['cycle_s'] = 80
        comparison = compare_many(BASE, {'H-02': h2})
        self.assertEqual(comparison['scenarios']['H-02']['migration_rule_id'], 'MIG-001')

if __name__ == '__main__':
    unittest.main()
