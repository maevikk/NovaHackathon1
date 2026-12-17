from __future__ import annotations
import copy, json, unittest
from pathlib import Path
from backend.analysis import compare_many, sensitivity, findings, kpi_passport, scenario_report
from backend.engine import simulate
from backend.model import ModelError

ROOT=Path(__file__).parents[1]
BASE=json.loads((ROOT/'data/venio_factory.json').read_text('utf-8'))

def scenarios():
    h1=copy.deepcopy(BASE);h1['settings']['transport_batch']=1
    h2=copy.deepcopy(BASE);next(n for n in h2['nodes'] if n['id']=='o8')['cycle_s']=120
    combo=copy.deepcopy(h1);next(n for n in combo['nodes'] if n['id']=='o8')['cycle_s']=120
    return {'H-01':h1,'H-02':h2,'Комбинированный':combo}

class AnalysisTests(unittest.TestCase):
    def test_scenarios_share_one_baseline_and_are_independent(self):
        h=scenarios();result=compare_many(BASE,h)
        self.assertEqual(BASE['settings']['transport_batch'],2)
        self.assertEqual(next(n for n in BASE['nodes'] if n['id']=='o8')['cycle_s'],171)
        self.assertEqual(h['H-01']['settings']['transport_batch'],1)
        self.assertEqual(next(n for n in h['H-01']['nodes'] if n['id']=='o8')['cycle_s'],171)
        self.assertEqual(h['H-02']['settings']['transport_batch'],2)
        self.assertEqual(next(n for n in h['H-02']['nodes'] if n['id']=='o8')['cycle_s'],120)
        self.assertEqual(result['scenarios']['Комбинированный']['changes'].__len__(),2)
        self.assertEqual(result['scenarios']['H-02']['deltas']['presented'],1)

    def test_sensitivity_uses_user_range_and_reports_migration(self):
        result=sensitivity(BASE,'cycle_s',120,171,6,'o8')
        self.assertEqual(len(result['points']),6)
        self.assertEqual(result['points'][0]['value'],120)
        self.assertEqual(result['points'][-1]['value'],171)
        self.assertTrue(all(x['bottleneck'] for x in result['points']))
        self.assertIn('пользователем',result['caveat'])

    def test_sensitivity_rejects_unspecified_invalid_ranges(self):
        with self.assertRaises(ModelError):sensitivity(BASE,'cycle_s',0,10,5,'o8')
        with self.assertRaises(ModelError):sensitivity(BASE,'workers',1,20,5,'missing')
        with self.assertRaises(ModelError):sensitivity(BASE,'unknown',1,2)

    def test_rule_findings_explain_potential_cycle_bottleneck(self):
        result=findings(BASE,simulate(BASE))
        finding=next(x for x in result if x['title'].startswith('Наибольший норматив'))
        self.assertIn('171 с/ед.',finding['evidence'])
        self.assertIn('120 с/ед.',finding['evidence'])
        self.assertEqual(finding['status'],'Потенциальное ограничение')
        self.assertIn('5 почему',finding['tools'])

    def test_kpi_passport_has_formula_units_origin_and_limitations(self):
        p=kpi_passport(BASE,simulate(BASE),'presented')
        self.assertEqual(p['unit'],'шт.')
        self.assertIn('событий',p['formula'].lower())
        self.assertIn('engine.py',p['source'])
        self.assertIn('фактическому',p['limitations'])
        bottleneck=kpi_passport(BASE,simulate(BASE),'bottleneck_cycle_s')
        self.assertEqual((bottleneck['value'],bottleneck['value_type']),(171,'Нормативное'))
        self.assertIn('цикл операции, с',bottleneck['inputs'])
        with self.assertRaises(ModelError):kpi_passport(BASE,simulate(BASE),'unknown')

    def test_scenario_report_contains_limitations_and_comparisons(self):
        report=scenario_report(BASE,scenarios(),'Очередь на О8')
        self.assertEqual(report['problem'],'Очередь на О8')
        self.assertIn('H-01',report['scenarios'])
        self.assertTrue(report['limitations'])
        self.assertIn('не доказательство',report['limitations'][0])

if __name__=='__main__':unittest.main()
