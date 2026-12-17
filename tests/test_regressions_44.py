from __future__ import annotations
import copy
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from backend.engine import compare, simulate

ROOT = Path(__file__).parents[1]
VENIO = json.loads((ROOT / 'data/venio_factory.json').read_text('utf-8'))


def venio_scenarios():
    baseline = copy.deepcopy(VENIO)
    batch_one = copy.deepcopy(baseline)
    batch_one['settings']['transport_batch'] = 1
    operation8 = copy.deepcopy(baseline)
    node = next(n for n in operation8['nodes'] if n['id'] == 'o8')
    node['cycle_s'] = 120
    node['cycle_basis'] = 'target_hypothesis_not_fact'
    catalog = {'active': 'batch_one', 'scenarios': {
        'batch_one': batch_one,
        'operation8_120': operation8,
        'custom': copy.deepcopy(baseline),
    }}
    return baseline, batch_one, operation8, catalog


class CalculationRegressionTests(unittest.TestCase):
    def test_h01_zero_trip_time_ordering_and_trip_time_sensitivity_are_model_behaviour(self):
        baseline, batch_one, _, _ = venio_scenarios()
        zero_base=simulate(baseline);zero_batch=simulate(batch_one)
        self.assertEqual((zero_base['presented'],zero_batch['presented']),(1,4))
        self.assertEqual(zero_batch['transport']['assumed_trip_time_s'],0)
        self.assertIn('порядке добавления событий',zero_batch['transport']['zero_time_event_order'])
        five_base=copy.deepcopy(baseline);five_batch=copy.deepcopy(batch_one)
        five_base['settings']['travel_s']=5;five_batch['settings']['travel_s']=5
        base_result=simulate(five_base);batch_result=simulate(five_batch)
        self.assertEqual((base_result['presented'],batch_result['presented']),(1,3))
        self.assertEqual(batch_result['transport']['warehouse_supply']['trip_time_s'],5)
        self.assertEqual(batch_result['transport']['inter_operation']['trip_time_s'],5)
        self.assertIn('обратный путь не моделируются',batch_result['transport']['trip_time_scope'])

    def test_isolated_venio_hypotheses_and_indicator_meanings(self):
        baseline, batch_one, operation8, _ = venio_scenarios()
        base_result = simulate(baseline)
        batch_result = simulate(batch_one)
        operation_result = simulate(operation8)
        self.assertEqual((baseline['settings']['transport_batch'], next(n for n in baseline['nodes'] if n['id']=='o8')['cycle_s']), (2, 171))
        self.assertEqual((batch_one['settings']['transport_batch'], next(n for n in batch_one['nodes'] if n['id']=='o8')['cycle_s']), (1, 171))
        self.assertEqual((operation8['settings']['transport_batch'], next(n for n in operation8['nodes'] if n['id']=='o8')['cycle_s']), (2, 120))
        self.assertEqual((baseline['settings']['takt_s'], batch_one['settings']['takt_s'], operation8['settings']['takt_s']), (120, 120, 120))
        self.assertEqual((base_result['presented'], batch_result['presented'], operation_result['presented']), (1, 4, 2))
        self.assertEqual((base_result['finished'], batch_result['finished'], operation_result['finished']), (2, 4, 2))
        self.assertEqual((base_result['not_transferred'], batch_result['not_transferred'], operation_result['not_transferred']), (9, 6, 8))
        self.assertEqual((base_result['modelled_wip_units'], batch_result['modelled_wip_units'], operation_result['modelled_wip_units']), (9, 6, 8))
        for model, result in ((baseline, base_result), (batch_one, batch_result), (operation8, operation_result)):
            self.assertEqual(result['planned_units'], model['settings']['target_units'])
            self.assertEqual(result['released'], model['settings']['release_units'])
            self.assertEqual(result['not_transferred'], result['released'] - result['presented'])
            self.assertNotIn('accepted', result)
            self.assertNotIn('rejected', result)
            self.assertFalse(result['customer_acceptance_modelled'])
            self.assertFalse(result['customer_rejections_modelled'])
            self.assertIn('не фактическая приёмка', result['indicator_definitions']['presented'])
            self.assertIn('завершилась операция ОТК', result['indicator_definitions']['finished'])
            self.assertIn('не число отказов', result['indicator_definitions']['not_transferred'])
            self.assertIn('ожидающих модельной передачи', result['wip_unit_definition'])
        self.assertEqual(batch_result['transport']['warehouse_supply']['batch_units'],1)
        self.assertEqual(batch_result['transport']['inter_operation']['batch_units'],1)
        self.assertEqual(base_result['transport']['warehouse_supply']['batch_units'],2)
        self.assertEqual(base_result['transport']['inter_operation']['batch_units'],2)
        self.assertEqual(batch_result['transport']['assumed_trip_time_s'],0)
        self.assertIn('обратный путь не моделируются',batch_result['transport']['trip_time_scope'])
        self.assertIn('порядке добавления событий',batch_result['transport']['zero_time_event_order'])
        self.assertEqual(VENIO['settings']['transport_batch'],2)
        self.assertEqual(next(n for n in VENIO['nodes'] if n['id']=='o8')['cycle_s'],171)

    def test_comparison_uses_same_baseline_and_target_pair(self):
        baseline, batch_one, _, _ = venio_scenarios()
        result = compare(baseline, batch_one)
        self.assertEqual(result['baseline']['presented'], simulate(baseline)['presented'])
        self.assertEqual(result['scenario']['presented'], simulate(batch_one)['presented'])
        self.assertEqual(result['scenario']['operations'][7]['cycle_s'], 171)
        self.assertEqual(result['baseline']['operations'][7]['cycle_s'], 171)

    def test_frontend_has_diagnostics_and_distinct_output_labels(self):
        js = (ROOT / 'frontend/app.js').read_text('utf-8')
        self.assertIn("['diagnostics','✳','Разбор проблем']", js)
        self.assertIn("case 'diagnostics'", js) if "case 'diagnostics'" in js else self.assertIn("function diagnosticsView()", js)
        self.assertIn('countLabel(items.length', js)
        self.assertIn("metric('Запущено в модель'", js)
        self.assertIn("metric('Завершено на ОТК'", js)
        self.assertIn("metric('Передано заказчику по модели'", js)
        self.assertIn("metric('Не передано заказчику к концу смены'", js)
        self.assertIn('Фактически предъявлено заказчику, шт.',js)
        self.assertIn('Фактически принято заказчиком, шт.',js)
        self.assertIn('Фактически отклонено заказчиком, шт.',js)
        self.assertIn("'не рассчитывается'",js)
        self.assertNotIn("metric('Принято заказчиком'", js)
        self.assertIn("metric('Модельное НЗП'", js)
        self.assertIn('data-why-step="${i}"', js)
        self.assertEqual(js.count("['d1','Команда и роли']"), 1)


class WorkspacePersistenceRegressionTests(unittest.TestCase):
    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        self.db = Path(self.tempdir.name) / 'regression.sqlite'
        self._start_server()
        self.cookies = urllib.request.HTTPCookieProcessor()
        self.client = urllib.request.build_opener(self.cookies)
        self.request('login', {'username':'admin','password': 'AdminPass2026Secure!'})

    def tearDown(self):
        self._stop_server()
        self.tempdir.cleanup()

    def _start_server(self):
        sock = socket.socket(); sock.bind(('127.0.0.1', 0)); self.port = sock.getsockname()[1]; sock.close()
        env = os.environ.copy(); env['PROCESSLAB_DB_PATH'] = str(self.db); env['PROCESSLAB_BOOTSTRAP_ADMIN_LOGIN']='admin'; env['PROCESSLAB_BOOTSTRAP_ADMIN_PASSWORD']='AdminPass2026Secure!'
        self.proc = subprocess.Popen([sys.executable, '-m', 'backend.server', '--port', str(self.port)], cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.base = f'http://127.0.0.1:{self.port}/api/v1/'
        for _ in range(60):
            try:
                urllib.request.urlopen(self.base + 'health', timeout=.3).close(); return
            except Exception:
                time.sleep(.1)
        raise AssertionError('Server did not start')

    def _stop_server(self):
        if getattr(self, 'proc', None) and self.proc.poll() is None:
            self.proc.terminate(); self.proc.wait(timeout=5)

    def request(self, route, body=None):
        data = json.dumps(body, ensure_ascii=False).encode('utf-8') if body is not None else None
        headers={'Content-Type':'application/json'} if data is not None else {}
        if data is not None and route!='login' and getattr(self,'csrf',None): headers['X-CSRF-Token']=self.csrf
        req = urllib.request.Request(self.base + route, data=data, headers=headers)
        with self.client.open(req, timeout=5) as response:
            result=json.load(response)
            if result.get('csrf_token'): self.csrf=result['csrf_token']
            return result

    def test_diagnostics_and_target_state_survive_server_restart(self):
        workspace = self.request('workspace?project_id=venio-c')
        baseline, batch_one, operation8, catalog = venio_scenarios()
        workspace.update({
            'baseline': baseline,
            'model': batch_one,
            'scenario_catalog': catalog,
            'dashboard_stage': 'target',
            'tools': {
                'problem': {'description':'Повторная проверка', 'operation_id':'o8'},
                'why':['Первый ответ','Второй ответ','Третий ответ','Четвёртый ответ','Пятый ответ'],
                'fishbone': {'люди':[{'text':'Наблюдение','status':'verified','evidence':'Замер 12:00'}], 'метод':[], 'материалы':[], 'оборудование':[], 'измерения':[], 'среда':[]},
                'd8': {f'd{i}': f'Этап {i}' for i in range(1,9)},
                'actuals': {'presented_units': 4, 'accepted_units': 3, 'rejected_units': 1},
            },
        })
        saved = self.request('workspace', workspace)
        self.assertTrue(saved.get('saved'))
        _, target, current = baseline, batch_one, baseline
        comparison = self.request('compare', {'baseline':current, 'scenario':target})
        self.assertEqual((comparison['baseline']['presented'], comparison['scenario']['presented']), (1, 4))
        self.assertEqual(workspace['scenario_catalog']['scenarios']['operation8_120']['settings']['transport_batch'], 2)
        self._stop_server()
        self._start_server()
        self.client = urllib.request.build_opener(self.cookies)
        self.request('login', {'username':'admin','password':'AdminPass2026Secure!'})
        loaded = self.request('workspace?project_id=venio-c')
        self.assertEqual(loaded['tools']['why'][4], 'Пятый ответ')
        self.assertEqual(loaded['tools']['fishbone']['люди'][0]['evidence'], 'Замер 12:00')
        self.assertEqual(loaded['tools']['d8']['d8'], 'Этап 8')
        self.assertEqual(loaded['tools']['actuals'],{'presented_units':4,'accepted_units':3,'rejected_units':1})
        self.assertEqual(loaded['dashboard_stage'], 'target')
        self.assertEqual(loaded['scenario_catalog']['active'], 'batch_one')
        self.assertEqual(loaded['model']['settings']['transport_batch'], 1)
        self.assertEqual(loaded['baseline']['settings']['transport_batch'], 2)
        self.assertEqual(next(n for n in loaded['model']['nodes'] if n['id']=='o8')['cycle_s'], 171)
        self.assertEqual(loaded['scenario_catalog']['scenarios']['operation8_120']['settings']['transport_batch'], 2)
        self.assertEqual(loaded['baseline']['settings']['transport_batch'], 2)

    def test_hypotheses_do_not_modify_the_shared_as_is_model(self):
        baseline, batch_one, operation8, _ = venio_scenarios()
        baseline_before=copy.deepcopy(baseline)
        batch_one['settings']['transport_batch']=1
        self.assertEqual((next(n for n in batch_one['nodes'] if n['id']=='o8')['cycle_s'],next(n for n in operation8['nodes'] if n['id']=='o8')['cycle_s']),(171,120))
        next(n for n in operation8['nodes'] if n['id']=='o8')['cycle_s']=120
        self.assertEqual((operation8['settings']['transport_batch'],batch_one['settings']['transport_batch']),(2,1))
        self.assertEqual(baseline,baseline_before)
        self.assertEqual((baseline['settings']['transport_batch'],next(n for n in baseline['nodes'] if n['id']=='o8')['cycle_s']),(2,171))

    def test_mismatched_active_scenario_is_rejected(self):
        workspace = self.request('workspace?project_id=venio-c')
        baseline, batch_one, operation8, catalog = venio_scenarios()
        workspace.update({'baseline':baseline, 'model':batch_one, 'scenario_catalog':catalog})
        workspace['scenario_catalog']['active'] = 'operation8_120'
        req = urllib.request.Request(self.base+'workspace', data=json.dumps(workspace).encode(), headers={'Content-Type':'application/json','X-CSRF-Token':self.csrf})
        with self.assertRaises(urllib.error.HTTPError) as error:
            self.client.open(req, timeout=5)
        self.assertEqual(error.exception.code, 422)


if __name__ == '__main__':
    unittest.main()
