from __future__ import annotations

import json
import os
import sqlite3
import unittest
from pathlib import Path
from unittest.mock import patch

from backend import assistant as assistantn

ROOT = Path(__file__).parents[1]


def workspace_data():
    model = json.loads((ROOT / 'data' / 'venio_factory.json').read_text('utf-8'))
    baseline = json.loads(json.dumps(model))
    model['settings']['transport_batch'] = 1
    return {
        'project_id': 'venio-c',
        'project_name': 'VENIO-C',
        'project_product': model.get('product'),
        'model': model,
        'baseline': baseline,
        'snapshots': {'Текущее': baseline, 'Целевое': model},
        'scenario_catalog': {'active': 'custom', 'scenarios': {'custom': model}},
        'tools': {'actuals': {'presented_units': None, 'accepted_units': None, 'rejected_units': None}},
    }


class FakeResponse:
    def __init__(self, value):
        self.body = json.dumps(value, ensure_ascii=False).encode('utf-8')

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def read(self, _limit=-1):
        return self.body


class AssistantTests(unittest.TestCase):
    def setUp(self):
        self.env = patch.dict(os.environ, {}, clear=True)
        self.env.start()
        assistantn._RUNTIME.update({'state': 'not_checked', 'message': 'Подключение ещё не проверялось.', 'last_success': None})

    def tearDown(self):
        self.env.stop()

    def test_missing_key_is_explicit_and_never_falls_back_to_rules(self):
        os.environ.update({'LLM_PROVIDER': 'alibaba_model_studio', 'QWEN_BASE_URL': 'https://example.test/v1'})
        status = assistantn.assistant_status()
        self.assertFalse(status['configured'])
        self.assertEqual(status['state'], 'not_configured')
        with patch.object(assistantn, '_api_request') as request:
            with self.assertRaisesRegex(RuntimeError, 'Qwen не настроен'):
                assistantn.run_chat({'id': 1, 'role': 'admin'}, workspace_data(), [], 'Проанализируй процесс')
            request.assert_not_called()

    def test_api_key_is_never_returned_in_status(self):
        os.environ.update({'LLM_PROVIDER': 'alibaba_model_studio', 'QWEN_BASE_URL': 'https://example.test/v1', 'QWEN_API_KEY': 'secret-test-token'})
        status = assistantn.assistant_status()
        self.assertTrue(status['configured'])
        self.assertNotIn('api_key', status)
        self.assertNotIn('secret-test-token', json.dumps(status))

    def test_ollama_is_default_and_requires_no_cloud_key(self):
        cfg = assistantn.config()
        self.assertEqual(cfg['provider'], 'ollama')
        self.assertEqual(cfg['model'], 'qwen3.5:4b')
        self.assertEqual(cfg['base_url'], 'http://127.0.0.1:11434')
        self.assertEqual(cfg['timeout'], 120)
        self.assertEqual(cfg['api_key'], '')
        self.assertIsNone(assistantn._configuration_error(cfg))

    def test_legacy_local_provider_can_run_without_key(self):
        os.environ.update({'LLM_PROVIDER': 'local', 'QWEN_BASE_URL': 'http://127.0.0.1:8000/v1'})
        status = assistantn.assistant_status()
        self.assertTrue(status['configured'])
        self.assertEqual(assistantn.config()['base_url'], 'http://127.0.0.1:8000/v1')

    def test_ollama_probe_detects_missing_model_and_available_model(self):
        os.environ.update({'OLLAMA_MODEL': 'qwen3.5:4b'})
        with patch.object(assistantn.urllib.request, 'urlopen', return_value=FakeResponse({'models': [{'name': 'other:latest'}]})):
            missing = assistantn._ollama_probe(assistantn.config())
        self.assertEqual(missing['state'], 'model_missing')
        self.assertIn('ollama pull qwen3.5:4b', missing['message'])
        with patch.object(assistantn.urllib.request, 'urlopen', return_value=FakeResponse({'models': [{'name': 'qwen3.5:4b'}]})):
            ready = assistantn._ollama_probe(assistantn.config())
        self.assertEqual(ready['state'], 'ready')

    def test_ollama_chat_uses_local_openai_compatible_endpoint_without_key(self):
        first = {'choices': [{'message': {'role': 'assistant', 'content': 'Привет'}}]}
        captures = []
        def fake_urlopen(request, timeout):
            captures.append((request.full_url, request.headers, timeout, json.loads(request.data.decode('utf-8'))))
            return FakeResponse(first)
        with patch.object(assistantn.urllib.request, 'urlopen', side_effect=fake_urlopen):
            result = assistantn._api_request([{'role': 'user', 'content': 'Привет'}], [])
        self.assertEqual(captures[0][0], 'http://127.0.0.1:11434/v1/chat/completions')
        self.assertNotIn('Authorization', captures[0][1])
        self.assertEqual(captures[0][2], 120)
        self.assertEqual(captures[0][3]['model'], 'qwen3.5:4b')
        self.assertEqual(result['choices'][0]['message']['content'], 'Привет')

    def test_openai_compatible_provider_requires_key(self):
        os.environ.update({'LLM_PROVIDER': 'openai_compatible', 'QWEN_BASE_URL': 'https://example.test/v1'})
        self.assertFalse(assistantn.assistant_status()['configured'])

    def test_cloud_api_key_is_never_sent_over_plain_http(self):
        os.environ.update({'LLM_PROVIDER': 'alibaba_model_studio', 'QWEN_BASE_URL': 'http://example.test/v1', 'QWEN_API_KEY': 'secret-test-token'})
        self.assertFalse(assistantn.assistant_status()['configured'])
        with patch.object(assistantn.urllib.request, 'urlopen') as request:
            with self.assertRaisesRegex(RuntimeError, 'HTTPS'):
                assistantn._api_request([], [])
            request.assert_not_called()

    def test_conversations_are_isolated_by_user_and_project(self):
        conn = sqlite3.connect(':memory:')
        try:
            conn.execute('CREATE TABLE users(id INTEGER PRIMARY KEY)')
            conn.execute('CREATE TABLE projects(id TEXT PRIMARY KEY)')
            conn.execute('INSERT INTO projects(id) VALUES(?)', ('venio-c',))
            conn.executemany('INSERT INTO users(id) VALUES(?)', [(1,), (2,)])
            assistantn.init_assistant(conn)
            first = assistantn.create_conversation(conn, {'id': 1, 'role': 'admin'}, 'venio-c')
            second = assistantn.create_conversation(conn, {'id': 2, 'role': 'admin'}, 'venio-c')
            self.assertEqual(len(assistantn.list_conversations(conn, 1, 'venio-c')), 1)
            self.assertEqual(assistantn.list_conversations(conn, 1, 'venio-c')[0]['id'], first['id'])
            self.assertIsNone(assistantn.get_conversation(conn, first['id'], 2))
            with self.assertRaisesRegex(assistantn.ModelError, 'недоступен'):
                assistantn.list_messages(conn, first['id'], 2)
            conn.execute('INSERT INTO assistant_messages(conversation_id,user_id,role,content,created_at) VALUES(?,?,?,?,?)', (first['id'], 1, 'user', 'test', 'now'))
            self.assertTrue(assistantn.delete_conversation(conn, first['id'], 1))
            self.assertEqual(conn.execute('SELECT COUNT(*) FROM assistant_messages WHERE conversation_id=?', (first['id'],)).fetchone()[0], 0)
            self.assertFalse(assistantn.delete_conversation(conn, second['id'], 1))
        finally:
            conn.close()

    def test_conversation_scope_is_invalidated_after_role_or_area_change(self):
        conn = sqlite3.connect(':memory:')
        try:
            conn.execute('CREATE TABLE users(id INTEGER PRIMARY KEY)')
            conn.execute('CREATE TABLE projects(id TEXT PRIMARY KEY)')
            conn.execute('INSERT INTO projects(id) VALUES(?)', ('venio-c',))
            conn.execute('INSERT INTO users(id) VALUES(?)', (7,))
            assistantn.init_assistant(conn)
            manager = {'id': 7, 'role': 'manager'}
            manager_chat = assistantn.create_conversation(conn, manager, 'venio-c')
            self.assertTrue(assistantn.conversation_access_allowed(manager_chat, manager))
            self.assertFalse(assistantn.conversation_access_allowed(manager_chat, {'id': 7, 'role': 'worker', 'production_area': 'Линия А'}))

            worker = {'id': 7, 'role': 'worker', 'production_area': 'Линия А'}
            worker_chat = assistantn.create_conversation(conn, worker, 'venio-c')
            self.assertTrue(assistantn.conversation_access_allowed(worker_chat, worker))
            self.assertFalse(assistantn.conversation_access_allowed(worker_chat, {'id': 7, 'role': 'worker', 'production_area': 'Линия Б'}))
            self.assertFalse(assistantn.conversation_access_allowed(worker_chat, {'id': 7, 'role': 'observer'}))

            demo_admin = {'id': 7, 'role': 'observer', 'demo_preview': True}
            demo_chat = assistantn.create_conversation(conn, demo_admin, 'demo-preview')
            self.assertTrue(assistantn.conversation_access_allowed(demo_chat, demo_admin))
            self.assertFalse(assistantn.conversation_access_allowed(demo_chat, {'id': 7, 'role': 'observer'}))
        finally:
            conn.close()

    def test_worker_toolset_contains_only_assigned_area_tool(self):
        data = workspace_data()
        data['model']['nodes'][1]['production_area'] = 'Линия А'
        data['model']['nodes'][2]['production_area'] = 'Линия Б'
        worker = {'id': 7, 'role': 'worker', 'production_area': 'Линия А'}
        specs, funcs = assistantn.build_toolset(worker, data)
        names = [item['function']['name'] for item in specs]
        self.assertEqual(names, ['get_worker_area'])
        result = funcs['get_worker_area']({})
        self.assertEqual([x['id'] for x in result['operations']], [data['model']['nodes'][1]['id']])
        self.assertEqual(result['area'], 'Линия А')

    def test_worker_does_not_receive_unassigned_or_unscoped_operations(self):
        data = workspace_data()
        data['model']['nodes'][1]['production_area'] = 'Линия Б'
        worker = {'id': 7, 'role': 'worker', 'production_area': 'Линия А'}
        specs, funcs = assistantn.build_toolset(worker, data)
        result = funcs['get_worker_area']({})
        self.assertEqual(result['operations'], [])
        self.assertIn('нет операций', result['message'])
        self.assertEqual(len(specs), 1)

    def test_ideal_model_is_not_fabricated(self):
        selected, label, error = assistantn._select_model(workspace_data(), 'IDEAL')
        self.assertIsNone(selected)
        self.assertEqual(label, 'IDEAL')
        self.assertIn('нет отдельной явно сохранённой модели IDEAL', error)

    def test_tool_arguments_are_validated_against_server_schema(self):
        specs, _ = assistantn.build_toolset({'id': 1, 'role': 'admin'}, workspace_data())
        good = assistantn._validate_tool_arguments(specs, 'get_value_stream_map', {'stage': 'AS-IS'})
        self.assertEqual(good, {'stage': 'AS-IS'})
        with self.assertRaisesRegex(assistantn.ModelError, 'неизвестные аргументы'):
            assistantn._validate_tool_arguments(specs, 'get_value_stream_map', {'stage': 'AS-IS', 'sql': 'DROP TABLE users'})
        with self.assertRaisesRegex(assistantn.ModelError, 'Недопустимое значение'):
            assistantn._validate_tool_arguments(specs, 'get_value_stream_map', {'stage': 'PRODUCTION'})

    def test_ollama_tool_call_round_trip_uses_backend_tool_without_cloud_headers(self):
        os.environ.update({'LLM_PROVIDER': 'ollama', 'OLLAMA_MODEL': 'qwen3.5:4b'})
        first = {'choices': [{'message': {
            'role': 'assistant',
            'tool_calls': [{'id': 'ollama-call-1', 'type': 'function', 'function': {'name': 'get_production_overview', 'arguments': '{}'}}],
        }}]}
        second = {'choices': [{'message': {'role': 'assistant', 'content': 'Сверила обзор производства по данным backend.'}}]}
        captures = []
        def fake_urlopen(request, timeout):
            captures.append((request, json.loads(request.data.decode('utf-8'))))
            return FakeResponse([first, second][len(captures) - 1])
        with patch.object(assistantn.urllib.request, 'urlopen', side_effect=fake_urlopen):
            answer = assistantn.run_chat({'id': 1, 'role': 'admin'}, workspace_data(), [], 'Что происходит с производством?')
        self.assertIn('данным backend', answer)
        self.assertEqual(len(captures), 2)
        self.assertEqual(captures[0][0].full_url, 'http://127.0.0.1:11434/v1/chat/completions')
        self.assertNotIn('Authorization', captures[0][0].headers)
        self.assertNotIn('tool_choice', captures[0][1])
        self.assertTrue(any(message.get('role') == 'tool' and message.get('tool_call_id') == 'ollama-call-1' for message in captures[1][1]['messages']))

    def test_qwen_tool_call_round_trip_uses_backend_tool_and_context(self):
        os.environ.update({
            'LLM_PROVIDER': 'alibaba_model_studio',
            'QWEN_BASE_URL': 'https://example.test/compatible-mode/v1',
            'QWEN_MODEL': 'qwen3.7-plus',
            'QWEN_API_KEY': 'secret-test-token',
        })
        first = {'choices': [{'message': {
            'role': 'assistant',
            'tool_calls': [{'id': 'call-overview', 'type': 'function', 'function': {'name': 'get_production_overview', 'arguments': '{}'}}],
        }}]}
        second = {'choices': [{'message': {'role': 'assistant', 'content': 'Производство проанализировано по данным модели; это не подтверждённые замеры.'}}]}
        captures = []

        def fake_urlopen(request, timeout):
            captures.append((request, timeout, json.loads(request.data.decode('utf-8'))))
            return FakeResponse([first, second][len(captures) - 1])

        with patch.object(assistantn.urllib.request, 'urlopen', side_effect=fake_urlopen):
            answer = assistantn.run_chat({'id': 1, 'role': 'admin'}, workspace_data(), [], 'Проанализируй текущее состояние')
        self.assertIn('не подтверждённые замеры', answer)
        self.assertEqual(len(captures), 2)
        self.assertEqual(captures[0][0].full_url, 'https://example.test/compatible-mode/v1/chat/completions')
        self.assertEqual(captures[0][0].get_header('Authorization'), 'Bearer secret-test-token')
        self.assertEqual(captures[0][2]['model'], 'qwen3.7-plus')
        second_messages = captures[1][2]['messages']
        self.assertTrue(any(message.get('role') == 'tool' and message.get('tool_call_id') == 'call-overview' for message in second_messages))
        self.assertEqual(assistantn.assistant_status()['state'], 'connected')

    def test_worker_cannot_invoke_general_analytics_tool(self):
        worker = {'id': 7, 'role': 'worker', 'production_area': 'Линия А'}
        specs, funcs = assistantn.build_toolset(worker, workspace_data())
        with self.assertRaises(KeyError):
            _ = funcs['get_production_overview']
        with self.assertRaisesRegex(assistantn.ModelError, 'не разрешён'):
            assistantn._validate_tool_arguments(specs, 'get_production_overview', {})

    def test_project_analytics_tools_use_existing_engines_and_are_read_only(self):
        data = workspace_data()
        before = json.dumps(data, ensure_ascii=False, sort_keys=True)
        specs, funcs = assistantn.build_toolset({'id': 1, 'role': 'admin'}, data)
        names = {item['function']['name'] for item in specs}
        self.assertEqual(names, {
            'get_production_overview', 'get_operations', 'get_operation_details',
            'get_production_kpis', 'get_bottlenecks', 'get_value_stream_map',
            'compare_production_models', 'get_scenarios', 'analyze_scenario',
            'get_expert_diagnostics', 'get_recommendations',
        })
        self.assertEqual(funcs['get_production_overview']({})['state'], 'TO-BE')
        self.assertTrue(funcs['get_operations']({})['operations'])
        self.assertEqual(funcs['get_operation_details']({'operation_id': 'o8'})['operation']['id'], 'o8')
        self.assertTrue(funcs['get_production_kpis']({})['passports'])
        self.assertIn('findings', funcs['get_bottlenecks']({}))
        self.assertTrue(funcs['get_value_stream_map']({'stage': 'AS-IS'})['available'])
        self.assertFalse(funcs['get_value_stream_map']({'stage': 'IDEAL'})['available'])
        self.assertIn('scenarios', funcs['get_scenarios']({}))
        self.assertIn('diagnostics', funcs['analyze_scenario']({'scenario_id': 'TO-BE'}))
        self.assertIn('scenarios', funcs['compare_production_models']({}))
        self.assertIn('recommendations', funcs['get_recommendations']({}))
        self.assertTrue(funcs['get_expert_diagnostics']({}))
        after = json.dumps(data, ensure_ascii=False, sort_keys=True)
        self.assertEqual(before, after, 'Все аналитические инструменты должны оставаться read-only')


if __name__ == '__main__':
    unittest.main()
