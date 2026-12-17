from __future__ import annotations
import json, subprocess, sys, socket, time, http.cookiejar, unittest, urllib.request, urllib.error, tempfile, os
from pathlib import Path
ROOT=Path(__file__).parents[1]
class ApiTests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  sock=socket.socket();sock.bind(('127.0.0.1',0));cls.port=sock.getsockname()[1];sock.close()
  cls.tempdir=tempfile.TemporaryDirectory();env=os.environ.copy();env['PROCESSLAB_DB_PATH']=str(Path(cls.tempdir.name)/'isolated.sqlite');env['PROCESSLAB_BOOTSTRAP_ADMIN_LOGIN']='admin';env['PROCESSLAB_BOOTSTRAP_ADMIN_PASSWORD']='AdminPass2026Secure!';env['PROCESSLAB_BOOTSTRAP_ADMIN_NAME']='Тестовый администратор';env.pop('QWEN_API_KEY',None);env.pop('DASHSCOPE_API_KEY',None);env['QWEN_PROVIDER']='alibaba_model_studio'
  cls.proc=subprocess.Popen([sys.executable,'-m','backend.server','--port',str(cls.port)],cwd=ROOT,env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
  cls.url=f'http://127.0.0.1:{cls.port}/api/v1/'
  cls.jar=http.cookiejar.CookieJar();cls.client=urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cls.jar))
  for i in range(100):
   try:urllib.request.urlopen(cls.url+'health',timeout=.5);break
   except Exception:time.sleep(.1)
  else:raise AssertionError('Server did not start')
 @classmethod
 def tearDownClass(cls):
  cls.proc.terminate();cls.proc.wait(timeout=5);cls.tempdir.cleanup()
 def request_json(self,route,body=None):
  url=self.url+route
  headers={'Content-Type':'application/json'} if body is not None else {}
  if body is not None and route!='login' and getattr(self,'csrf',None):headers['X-CSRF-Token']=self.csrf
  req=urllib.request.Request(url,json.dumps(body).encode('utf8') if body is not None else None,headers=headers)
  with self.client.open(req,timeout=3) as r:
   data=json.load(r)
   if data.get('csrf_token'):self.csrf=data['csrf_token']
   return r.status,data
 def test_access_control_and_workflow(self):
  # Тест выполняется сначала без cookie, а затем проверяет вход, загрузку модели и получение результата.
  with self.assertRaises(urllib.error.HTTPError) as cm:self.request_json('demo')
  self.assertEqual(cm.exception.code,401)
  with self.assertRaises(urllib.error.HTTPError) as cm:self.request_json('login',{'username':'admin','password':'invalid'})
  self.assertEqual(cm.exception.code,401)
  _,response=self.request_json('login',{'username':'admin','password':'AdminPass2026Secure!'})
  self.assertTrue(response['authenticated'])
  _,model=self.request_json('demo')
  _,valid=self.request_json('validate',model)
  self.assertTrue(valid['valid'])
  wrong_version=json.loads(json.dumps(model));wrong_version['schema_version']=3
  with self.assertRaises(urllib.error.HTTPError) as cm:self.request_json('validate',wrong_version)
  self.assertEqual(cm.exception.code,422)
  _,result=self.request_json('simulate',model)
  self.assertEqual(result['potential_bottleneck']['id'],'o8')
  m2=json.loads(json.dumps(model));next(n for n in m2['nodes'] if n['id']=='o8')['cycle_s']=120
  _,comparison=self.request_json('compare',{'baseline':model,'scenario':m2})
  self.assertIn('delta',comparison)
  bad=json.loads(json.dumps(model));bad['nodes'][1]['cycle_s']=-5
  with self.assertRaises(urllib.error.HTTPError) as cm:self.request_json('simulate',bad)
  self.assertEqual(cm.exception.code,422)
  self.request_json('logout',{})
  with self.assertRaises(urllib.error.HTTPError) as cm:self.request_json('generic')
  self.assertEqual(cm.exception.code,401)
 def test_project_catalog_isolated_and_venio_protected(self):
  self.request_json('login',{'username':'admin','password':'AdminPass2026Secure!'})
  _,catalog=self.request_json('projects')
  self.assertEqual([p['id'] for p in catalog['projects']],['venio-c'])
  _,venio=self.request_json('workspace?project_id=venio-c')
  self.assertEqual(venio['baseline']['settings']['transport_batch'],2)
  self.assertEqual(venio['model']['settings']['transport_batch'],1)
  _,created=self.request_json('projects/create',{'name':'Участок испытаний','product':'Изделие Y'})
  project_id=created['project']['id'];self.assertNotEqual(project_id,'venio-c')
  _,other=self.request_json('workspace?project_id='+project_id)
  self.assertEqual(other['model']['name'],'Участок испытаний')
  other['model']['settings']['transport_batch']=1
  other['project_id']=project_id
  self.request_json('workspace',other)
  _,venio_after=self.request_json('workspace?project_id=venio-c')
  self.assertEqual(venio_after['baseline']['settings']['transport_batch'],2)
  self.assertEqual(venio_after['model']['settings']['transport_batch'],1)
  _,copy=self.request_json('projects/duplicate',{'project_id':project_id,'name':'Копия испытаний'})
  copy_id=copy['project']['id'];self.assertNotEqual(copy_id,project_id)
  _,copied_workspace=self.request_json('workspace?project_id='+copy_id)
  self.assertEqual(copied_workspace['model']['settings']['transport_batch'],1)
  with self.assertRaises(urllib.error.HTTPError) as cm:self.request_json('projects/delete',{'project_id':'venio-c'})
  self.assertEqual(cm.exception.code,422)
  self.request_json('projects/delete',{'project_id':project_id})
  with self.assertRaises(urllib.error.HTTPError) as cm:self.request_json('workspace?project_id='+project_id)
  self.assertEqual(cm.exception.code,404)
  _,source=self.request_json('generic')
  _,imported=self.request_json('projects/import',{'model':source,'name':'Импортированный процесс','product':'Изделие Z'})
  _,imported_workspace=self.request_json('workspace?project_id='+imported['project']['id'])
  self.assertEqual(imported_workspace['baseline']['name'],'Импортированный процесс')
  source['schema_version']=3
  with self.assertRaises(urllib.error.HTTPError) as cm:self.request_json('projects/import',{'model':source,'name':'Некорректная версия'})
  self.assertEqual(cm.exception.code,422)
 def test_scenario_lab_analysis_kpi_and_report_endpoints(self):
  self.request_json('login',{'username':'admin','password':'AdminPass2026Secure!'})
  _,base=self.request_json('demo')
  h1=json.loads(json.dumps(base));h1['settings']['transport_batch']=1
  h2=json.loads(json.dumps(base));next(n for n in h2['nodes'] if n['id']=='o8')['cycle_s']=120
  combined=json.loads(json.dumps(h1));next(n for n in combined['nodes'] if n['id']=='o8')['cycle_s']=120
  _,many=self.request_json('scenarios',{'baseline':base,'scenarios':{'H-01':h1,'H-02':h2,'Комбинированный':combined}})
  self.assertEqual(len(many['scenarios']),3)
  _,sweep=self.request_json('sensitivity',{'model':base,'parameter':'cycle_s','start':50,'end':171,'steps':7,'operation_id':'o8'})
  self.assertTrue(sweep['bottleneck_migrations'])
  _,analysis=self.request_json('analysis',{'model':base,'baseline':base,'scenarios':{'batch_one':h1,'operation8_120':h2}})
  self.assertTrue(any(x['status']=='Потенциальное ограничение' for x in analysis['findings']))
  self.assertIn('rule_id',analysis['findings'][0])
  self.assertTrue(any(x.get('scenario_id')=='operation8_120' for x in analysis['recommendations']))
  _,assistant_status=self.request_json('assistant/status')
  self.assertFalse(assistant_status['configured'])
  self.assertEqual(assistant_status['state'],'ollama_unavailable')
  req=urllib.request.Request(self.url+'assistant',data=json.dumps({'question':'Проанализируй производство'}).encode('utf-8'),headers={'Content-Type':'application/json','X-CSRF-Token':self.csrf})
  with self.assertRaises(urllib.error.HTTPError) as cm: self.client.open(req,timeout=3)
  self.assertEqual(cm.exception.code,503)
  err=json.loads(cm.exception.read().decode('utf-8'))
  self.assertEqual(err['error'],'qwen_not_configured')
  self.assertIn('локальной Ollama',err['message'])
  _,passport=self.request_json('kpi-passport',{'model':base,'key':'presented'})
  self.assertEqual(passport['unit'],'шт.')
  self.assertTrue(passport['intermediate_steps'])
  _,report=self.request_json('scenario-report',{'baseline':base,'scenarios':{'H-01':h1},'problem':'Очередь на О8'})
  self.assertEqual(report['problem'],'Очередь на О8')
  self.assertTrue(report['recommendations'])
if __name__=='__main__':unittest.main()
