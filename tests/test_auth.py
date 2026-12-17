from __future__ import annotations
import http.cookiejar, json, os, socket, sqlite3, subprocess, sys, tempfile, time, urllib.request, urllib.error, unittest
from pathlib import Path
ROOT=Path(__file__).parents[1]
class AuthRBACIntegrationTests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  cls.tmp=tempfile.TemporaryDirectory();cls.db=Path(cls.tmp.name)/'auth.sqlite'
  # Создайте исходную строку рабочей области, чтобы подтвердить сохранность производственных данных при миграции авторизации.
  import copy
  model=json.loads((ROOT/'data/venio_factory.json').read_text('utf-8'));baseline=copy.deepcopy(model);target=copy.deepcopy(model);target['settings']['transport_batch']=1
  legacy={'project_id':'venio-c','model':target,'baseline':baseline,'snapshots':{'Текущее':baseline,'Целевое':target},'tools':{'why':['','','','',''],'fishbone':{},'d8':{},'actuals':{'presented_units':None,'accepted_units':None,'rejected_units':None}}}
  conn=sqlite3.connect(cls.db);conn.execute('CREATE TABLE workspace (id INTEGER PRIMARY KEY CHECK (id=1), payload TEXT NOT NULL, updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)');conn.execute('INSERT INTO workspace(id,payload) VALUES(1,?)',(json.dumps(legacy,ensure_ascii=False),));conn.commit();conn.close()
  sock=socket.socket();sock.bind(('127.0.0.1',0));cls.port=sock.getsockname()[1];sock.close()
  env=os.environ.copy();env['PROCESSLAB_DB_PATH']=str(cls.db);env['PROCESSLAB_BOOTSTRAP_ADMIN_LOGIN']='root';env['PROCESSLAB_BOOTSTRAP_ADMIN_PASSWORD']='RootPassword2026!';env['PROCESSLAB_BOOTSTRAP_ADMIN_NAME']='Корневой администратор';env.pop('QWEN_API_KEY',None);env.pop('DASHSCOPE_API_KEY',None);env['QWEN_PROVIDER']='alibaba_model_studio'
  cls.proc=subprocess.Popen([sys.executable,'-m','backend.server','--port',str(cls.port)],cwd=ROOT,env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
  cls.base=f'http://127.0.0.1:{cls.port}/api/v1/'
  for _ in range(60):
   try:urllib.request.urlopen(cls.base+'health',timeout=.3).close();break
   except Exception:time.sleep(.1)
  else:raise AssertionError('server did not start')
 @classmethod
 def tearDownClass(cls):cls.proc.terminate();cls.proc.wait(timeout=5);cls.tmp.cleanup()
 def client(self):
  jar=http.cookiejar.CookieJar();return urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar)),{'csrf':None}
 def call(self,client,state,route,body=None,expect=200,csrf=True):
  data=json.dumps(body,ensure_ascii=False).encode() if body is not None else None
  headers={'Content-Type':'application/json'} if data is not None else {}
  if data is not None and route!='login' and csrf and state.get('csrf'):headers['X-CSRF-Token']=state['csrf']
  req=urllib.request.Request(self.base+route,data=data,headers=headers)
  try:r=client.open(req,timeout=5)
  except urllib.error.HTTPError as e:r=e
  payload=json.loads(r.read())
  self.assertEqual(r.status,expect,(route,payload))
  if payload.get('csrf_token'):state['csrf']=payload['csrf_token']
  return payload
 def login(self,username,password):
  c,s=self.client();self.call(c,s,'login',{'username':username,'password':password});return c,s
 def admin(self):return self.login('root','RootPassword2026!')
 def create_user(self,role,username,area=None):
  c,s=self.admin();return self.call(c,s,'admin/users/create',{'full_name':username+' User','username':username,'role':role,'production_area':area,'temporary_password':'TempPassword2026!'},201)
 def test_bootstrap_and_no_password_plaintext(self):
  c,s=self.admin();profile=self.call(c,s,'profile')['user'];self.assertEqual(profile['role'],'admin')
  conn=sqlite3.connect(self.db);stored=conn.execute('select password_hash from users where username=?',('root',)).fetchone()[0];conn.close()
  self.assertNotEqual(stored,'RootPassword2026!');self.assertTrue(stored.startswith('$argon2id$'))
 def test_all_roles_and_direct_api_enforcement(self):
  for role,name in [('manager','mgr'),('analyst','anl'),('worker','wrk'),('observer','obs')]:self.create_user(role,name,'Участок А' if role=='worker' else None)
  admin,ast=self.admin()
  projects=self.call(admin,ast,'projects')['projects'];self.assertTrue(projects)
  for username,role in [('mgr','manager'),('anl','analyst'),('wrk','worker'),('obs','observer')]:
   c,st=self.login(username,'TempPassword2026!')
   profile=self.call(c,st,'profile')['user'];self.assertEqual(profile['role'],role);self.assertTrue(profile['must_change_password'])
   # До обязательной смены пароля доступ к остальным разделам приложения ограничен.
   self.call(c,st,'projects',expect=403) if role=='worker' else self.call(c,st,'projects',expect=403)
   self.call(c,st,'password/change',{'old_password':'TempPassword2026!','new_password':'ChangedPassword2026!','confirm_password':'ChangedPassword2026!'})
   self.call(c,st,'profile')
   if role in ('manager','observer'):
    self.call(c,st,'projects')
    self.call(c,st,'workspace',{'project_id':'venio-c'},expect=403)
   if role=='analyst':
    w=self.call(c,st,'workspace?project_id=venio-c')
    w['model']['settings']['transport_batch']=1
    self.call(c,st,'workspace',w)
   if role=='worker':
    self.call(c,st,'worker/area')['operations']
    self.call(c,st,'workspace?project_id=venio-c',expect=403)
   self.call(c,st,'admin/users',expect=403)
   self.call(c,st,'admin/users/update',{'user_id':1,'full_name':'Escalated','role':'admin'},expect=403)
   if role in ('manager','observer'):
    self.call(c,st,'projects/create',{'name':'Forbidden project'},expect=403)
   if role=='manager':self.call(c,st,'sensitivity',{'model':{}},expect=403)
   if role=='observer':self.call(c,st,'scenario-report',{'baseline':{},'scenarios':{}},expect=403)
   if role=='worker':self.call(c,st,'assistant',{'question':'test'},expect=503)
   self.call(c,st,'admin/users/create',{'full_name':'Escalation','username':'evil'+username,'role':'admin','temporary_password':'TempPassword2026!'},expect=403)
   self.call(c,st,'logout',{})
 def test_csrf_required_for_mutations(self):
  c,s=self.admin()
  self.call(c,s,'projects/create',{'name':'Без CSRF'},expect=403,csrf=False)
 def test_admin_cannot_remove_last_active_admin(self):
  c,s=self.admin()
  self.call(c,s,'admin/users/update',{'user_id':1,'full_name':'Root','email':'','role':'analyst','production_area':''},expect=422)
  self.call(c,s,'admin/users/block',{'user_id':1,'blocked':True},expect=422)
 def test_change_password_and_old_password_validation(self):
  self.create_user('observer','passuser')
  c,s=self.login('passuser','TempPassword2026!')
  self.call(c,s,'password/change',{'old_password':'wrong','new_password':'ChangedPassword2026!','confirm_password':'ChangedPassword2026!'},expect=422)
  self.call(c,s,'password/change',{'old_password':'TempPassword2026!','new_password':'ChangedPassword2026!','confirm_password':'notmatching'},expect=422)
  self.call(c,s,'password/change',{'old_password':'TempPassword2026!','new_password':'ChangedPassword2026!','confirm_password':'ChangedPassword2026!'})
  self.call(c,s,'logout',{})
  self.call(c,s,'login',{'username':'passuser','password':'ChangedPassword2026!'})
 def test_demo_role_preview_is_server_isolated(self):
  c,s=self.admin()
  self.call(c,s,'demo-preview/start',{'role':'observer'})
  session=self.call(c,s,'session')['user'];self.assertEqual(session['role'],'observer');self.assertTrue(session['demo_preview']);self.assertEqual(session['real_role'],'admin')
  projects=self.call(c,s,'projects')['projects'];self.assertEqual([x['id'] for x in projects],['demo-preview'])
  workspace=self.call(c,s,'workspace?project_id=demo-preview');self.assertEqual(workspace['project_id'],'demo-preview')
  self.call(c,s,'workspace',workspace,expect=403)
  self.call(c,s,'admin/users',expect=403)
  self.call(c,s,'projects/create',{'name':'Must not persist'},expect=403)
  self.call(c,s,'demo-preview/stop',{})
  self.assertEqual(self.call(c,s,'session')['user']['role'],'admin')
 def test_worker_profile_has_no_unscoped_workspace(self):
  created=self.create_user('worker','workerarea','Несуществующий участок')
  c,s=self.login('workerarea','TempPassword2026!')
  self.call(c,s,'password/change',{'old_password':'TempPassword2026!','new_password':'ChangedPassword2026!','confirm_password':'ChangedPassword2026!'})
  self.call(c,s,'workspace?project_id=venio-c',expect=403)
  area=self.call(c,s,'worker/area')
  self.assertEqual(area['operations'],[])
  self.assertIn('нет операций',area['message'])
 def test_login_lockout_after_eight_failed_attempts(self):
  self.create_user('observer','lockuser')
  c,s=self.client()
  for _ in range(8):self.call(c,s,'login',{'username':'lockuser','password':'WrongPassword2026!'},expect=401)
  self.call(c,s,'login',{'username':'lockuser','password':'TempPassword2026!'},expect=401)
 def test_password_change_terminates_other_sessions(self):
  self.create_user('observer','multisession')
  c1,s1=self.login('multisession','TempPassword2026!');c2,s2=self.login('multisession','TempPassword2026!')
  self.call(c1,s1,'password/change',{'old_password':'TempPassword2026!','new_password':'ChangedPassword2026!','confirm_password':'ChangedPassword2026!'})
  self.call(c2,s2,'profile',expect=401)
 def test_legacy_workspace_migration_preserves_model(self):
  c,s=self.admin();workspace=self.call(c,s,'workspace?project_id=venio-c')
  self.assertEqual(workspace['baseline']['settings']['transport_batch'],2)
  self.assertEqual(workspace['model']['settings']['transport_batch'],1)
  self.assertGreaterEqual(len(workspace['model']['nodes']),10)
 def test_admin_reset_requires_new_password_and_revokes_sessions(self):
  created=self.create_user('observer','resetme')
  old_client,old_state=self.login('resetme','TempPassword2026!')
  admin,admin_state=self.admin()
  self.call(admin,admin_state,'admin/users/reset-password',{'user_id':created['user_id'],'temporary_password':'ResetPassword2026!'})
  self.call(old_client,old_state,'profile',expect=401)
  fresh,fresh_state=self.login('resetme','ResetPassword2026!')
  profile=self.call(fresh,fresh_state,'profile')['user'];self.assertTrue(profile['must_change_password'])
  self.call(fresh,fresh_state,'projects',expect=403)
 def test_forgot_password_does_not_claim_email_was_sent(self):
  client,state=self.client()
  result=self.call(client,state,'password/forgot',{'email':'someone@example.test'})
  self.assertIn('администратор',result['message'])
  self.assertNotIn('отправлено',result['message'].lower())
 def test_blocking_invalidates_sessions_and_audit(self):
  created=self.create_user('observer','blockme')
  c,s=self.login('blockme','TempPassword2026!')
  admin,ast=self.admin();self.call(admin,ast,'admin/users/block',{'user_id':created['user_id'],'blocked':True})
  self.call(c,s,'profile',expect=401)
  entries=self.call(admin,ast,'admin/audit')['entries']
  self.assertTrue(any(x['action']=='user_blocked' for x in entries))
if __name__=='__main__':unittest.main()
