"""Локальный сервер Python и SQLite с авторизацией Argon2id и серверной проверкой RBAC.

Приложение остаётся локальным прототипом; не публикуйте его в открытом интернете.
Оно не является сертификатом безопасности или подтверждением соответствия требованиям ФЗ-152.
"""
from __future__ import annotations
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import urlsplit, parse_qs
import json, os, secrets, time, hmac, hashlib, mimetypes, sqlite3, re, uuid
from .engine import simulate, compare
from .analysis import compare_many, sensitivity, findings, recommendations, decision_support, kpi_passport, scenario_report
from .model import validate, ModelError
from . import auth as authn
from . import assistant as assistantn

ROOT=Path(__file__).resolve().parent.parent
FRONT=ROOT/'frontend'; DATA=ROOT/'data'
MAX_BYTES=1024*1024
DB_PATH=Path(os.environ.get('PROCESSLAB_DB_PATH',DATA/'processlab.sqlite'))
PROJECT_ID_RE=re.compile(r'^[a-zA-Z0-9][a-zA-Z0-9_-]{0,79}$')

def db_connect():
    DB_PATH.parent.mkdir(parents=True,exist_ok=True)
    conn=sqlite3.connect(DB_PATH)
    authn.init_auth(conn)
    authn.bootstrap_admin(conn)
    conn.execute('CREATE TABLE IF NOT EXISTS workspace (id INTEGER PRIMARY KEY CHECK (id=1), payload TEXT NOT NULL, updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)')
    conn.execute('CREATE TABLE IF NOT EXISTS projects (id TEXT PRIMARY KEY, name TEXT NOT NULL, product TEXT NOT NULL, payload TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)')
    assistantn.init_assistant(conn)
    # Однократно перенесите исходную базу с одной рабочей областью. Сохраните прежнюю строку
    # без изменений как резервную копию, пока активируется новая запись проекта.
    if conn.execute('SELECT COUNT(*) FROM projects').fetchone()[0]==0:
        legacy=conn.execute('SELECT payload FROM workspace WHERE id=1').fetchone()
        if legacy:
            payload=json.loads(legacy[0]); model=payload.get('model',{})
            payload['project_id']='venio-c'
            conn.execute('INSERT OR IGNORE INTO projects(id,name,product,payload) VALUES(?,?,?,?)',('venio-c',model.get('name','VENIO-C'),model.get('product',''),json.dumps(payload,ensure_ascii=False,allow_nan=False)))
        else:
            payload=default_workspace(); model=payload['model']
            conn.execute('INSERT OR IGNORE INTO projects(id,name,product,payload) VALUES(?,?,?,?)',('venio-c',model['name'],model.get('product',''),json.dumps(payload,ensure_ascii=False,allow_nan=False)))
    conn.commit()
    return conn

def default_workspace():
    model=json.loads((DATA/'venio_factory.json').read_text('utf-8'))
    baseline=json.loads(json.dumps(model))
    # Подготовленное целевое состояние — транспортный сценарий с одним изменяемым фактором.
    model['settings']['transport_batch']=1
    return {'project_id':'venio-c','model':model,'baseline':baseline,'snapshots':{'Текущее':baseline,'Целевое':model},'tools':{'why':['','','','',''],'fishbone':{'люди':'','метод':'','материалы':'','оборудование':'','измерения':'','среда':''},'d8':{},'actuals':{'presented_units':None,'accepted_units':None,'rejected_units':None}}}


def demo_preview_workspace():
    model=json.loads((DATA/'generic_example.json').read_text('utf-8'))
    baseline=json.loads(json.dumps(model));model['id']='demo-preview';baseline['id']='demo-preview'
    return {'project_id':'demo-preview','project_name':'Демонстрационная модель (тестовые данные)','project_product':model.get('product',''),'model':model,'baseline':baseline,'snapshots':{'Текущее':baseline,'Целевое':model},'tools':{'why':['','','','',''],'fishbone':{},'d8':{},'actuals':{'presented_units':None,'accepted_units':None,'rejected_units':None}}}

def valid_project_id(project_id):
    if not isinstance(project_id,str) or not PROJECT_ID_RE.fullmatch(project_id):raise ModelError('Некорректный идентификатор проекта')
    return project_id

def read_workspace(project_id='venio-c'):
    valid_project_id(project_id)
    conn=db_connect()
    try:
        row=conn.execute('SELECT payload FROM projects WHERE id=?',(project_id,)).fetchone()
        return json.loads(row[0]) if row else None
    finally: conn.close()

def list_projects():
    conn=db_connect()
    try:return [{'id':r[0],'name':r[1],'product':r[2],'updated_at':r[3]} for r in conn.execute("SELECT id,name,product,updated_at FROM projects ORDER BY CASE WHEN id=? THEN 0 ELSE 1 END,name COLLATE NOCASE",('venio-c',))]
    finally:conn.close()

def validate_workspace(payload):
    if not isinstance(payload,dict):raise ModelError('Рабочее состояние должно быть объектом')
    validate(payload['model']); validate(payload['baseline'])
    stage=payload.get('dashboard_stage','current')
    if stage not in {'current','target'}:raise ModelError('dashboard_stage: ожидается текущее или целевое состояние')
    catalog=payload.get('scenario_catalog')
    if catalog is not None:
        if not isinstance(catalog,dict) or not isinstance(catalog.get('active'),str) or not isinstance(catalog.get('scenarios'),dict):
            raise ModelError('scenario_catalog: ожидается выбранный сценарий и список моделей')
        scenarios=catalog['scenarios'];active=catalog['active']
        if not scenarios or len(scenarios)>8 or active not in scenarios:
            raise ModelError('scenario_catalog: выберите сохранённый целевой сценарий')
        for scenario_id,scenario_model in scenarios.items():
            if not isinstance(scenario_id,str) or not scenario_id or len(scenario_id)>60:
                raise ModelError('scenario_catalog: некорректный идентификатор сценария')
            try:validate(scenario_model)
            except (KeyError,TypeError) as exc:raise ModelError(f'scenario_catalog.{scenario_id}: некорректная модель') from exc
        if scenarios[active]!=payload['model']:
            raise ModelError('scenario_catalog: выбранный сценарий должен совпадать с целевой моделью')
    tools=payload.get('tools',{})
    if not isinstance(tools,dict):raise ModelError('tools: ожидается объект')
    why=tools.get('why',[])
    if not isinstance(why,list) or len(why)>5 or any(not isinstance(x,str) or len(x)>2000 for x in why):
        raise ModelError('Разбор «5 почему»: ожидается до пяти текстовых ответов длиной до 2000 символов')
    problem=tools.get('problem',{})
    if not isinstance(problem,dict) or not isinstance(problem.get('description',''),str) or len(problem.get('description',''))>1200 or not isinstance(problem.get('operation_id',''),str):
        raise ModelError('Контекст проблемы: проверьте описание и ID операции')
    if len(problem.get('operation_id',''))>60:raise ModelError('ID операции в контексте проблемы слишком длинный')
    fishbone=tools.get('fishbone',{})
    categories={'люди','метод','материалы','оборудование','измерения','среда'}
    if not isinstance(fishbone,dict) or any(k not in categories for k in fishbone):raise ModelError('Диаграмма причин: неизвестная группа')
    for category,items in fishbone.items():
        if isinstance(items,str):items=[items] # В ранее сохранённых рабочих областях для каждой группы использовалось одно текстовое значение.
        if not isinstance(items,list) or len(items)>30:raise ModelError(f'Диаграмма причин · {category}: ожидается список до 30 пунктов')
        for item in items:
            if isinstance(item,str):
                if len(item)>1000:raise ModelError(f'Диаграмма причин · {category}: текст слишком длинный')
                continue
            if not isinstance(item,dict) or not isinstance(item.get('text',''),str) or len(item.get('text',''))>1000 or item.get('status','unverified') not in {'unverified','verified'} or not isinstance(item.get('evidence',''),str) or len(item.get('evidence',''))>500:
                raise ModelError(f'Диаграмма причин · {category}: некорректная причина')
            if item.get('status')=='verified' and not item.get('evidence','').strip():raise ModelError(f'Диаграмма причин · {category}: для подтверждения требуется свидетельство')
    d8=tools.get('d8',{})
    if not isinstance(d8,dict) or len(d8)>24 or any(not isinstance(k,str) or len(k)>80 or not isinstance(v,str) or len(v)>8000 for k,v in d8.items()):
        raise ModelError('Бланк 8D: проверьте текстовые поля, длина записи не более 8000 символов')
    actuals=tools.get('actuals',{})
    if not isinstance(actuals,dict):raise ModelError('tools.actuals: ожидается объект')
    # Ранее поля `units` и `production_fact` использовались для фактического
    # количества, принятого заказчиком. Продолжайте читать их как совместимый
    # псевдоним, но не смешивайте этот факт с модельными показателями предъявления.
    actual_counts={
        'presented_units':actuals.get('presented_units'),
        'accepted_units':actuals.get('accepted_units',actuals.get('units',actuals.get('production_fact'))),
        'rejected_units':actuals.get('rejected_units'),
    }
    for key,value in actual_counts.items():
        if value is not None and (isinstance(value,bool) or not isinstance(value,int) or not 0<=value<=10000):
            raise ModelError(f'tools.actuals.{key}: ожидается целое число от 0 до 10000 или пустое значение')
    actual_presented=actual_counts['presented_units']
    if actual_presented is not None:
        for key in ('accepted_units','rejected_units'):
            value=actual_counts[key]
            if value is not None and value>actual_presented:
                raise ModelError(f'tools.actuals.{key}: значение не может превышать фактически предъявленное количество')
        accepted=actual_counts['accepted_units']; rejected=actual_counts['rejected_units']
        if accepted is not None and rejected is not None and accepted+rejected>actual_presented:
            raise ModelError('tools.actuals: сумма фактически принятых и отклонённых изделий не может превышать фактически предъявленное количество')
    return payload

def write_workspace(payload):
    validate_workspace(payload)
    project_id=valid_project_id(payload.get('project_id','venio-c'))
    payload['project_id']=project_id
    raw=json.dumps(payload,ensure_ascii=False,allow_nan=False)
    if len(raw.encode('utf-8'))>MAX_BYTES: raise ModelError('Состояние превышает 1 МБ')
    model=payload['model'];name=str(payload.get('project_name') or model.get('name') or project_id)[:160];product=str(payload.get('project_product') or model.get('product') or '')[:160]
    conn=db_connect()
    try:
        conn.execute('INSERT INTO projects(id,name,product,payload) VALUES(?,?,?,?) ON CONFLICT(id) DO UPDATE SET name=excluded.name,product=excluded.product,payload=excluded.payload,updated_at=CURRENT_TIMESTAMP',(project_id,name,product,raw))
        conn.commit()
    finally: conn.close()

def create_project(model,name,product='',project_id=None,baseline=None,tools=None):
    validate(model)
    name=str(name or '').strip();product=str(product or '').strip()
    if not name or len(name)>160:raise ModelError('Название проекта: укажите от 1 до 160 символов')
    if len(product)>160:raise ModelError('Название продукта не должно превышать 160 символов')
    project_id=valid_project_id(project_id or ('project-'+uuid.uuid4().hex))
    model=json.loads(json.dumps(model));model['id']=project_id;model['name']=name
    if product:model['product']=product
    baseline=json.loads(json.dumps(baseline if baseline is not None else model));baseline['id']=project_id;baseline['name']=name
    if product:baseline['product']=product
    payload={'project_id':project_id,'project_name':name,'project_product':product,'model':model,'baseline':baseline,'snapshots':{'Текущее':baseline,'Целевое':model},'tools':tools or {'why':['','','','',''],'fishbone':{},'d8':{},'actuals':{'presented_units':None,'accepted_units':None,'rejected_units':None}}}
    write_workspace(payload)
    return payload

def duplicate_project(source_id,name):
    source=read_workspace(valid_project_id(source_id))
    if source is None:raise ModelError('Исходный проект не найден')
    model=json.loads(json.dumps(source['model']));product=source.get('project_product') or model.get('product','')
    return create_project(model,name,product,baseline=source['baseline'],tools=source.get('tools',{}))
FILES={'/':'index.html','/index.html':'index.html','/app.js':'app.js','/styles.css':'styles.css'}
DIAGRAMS={'/diagrams/as_is_kpsc.svg':'as_is_kpsc.svg','/diagrams/to_be_hypothesis.svg':'to_be_hypothesis.svg'}

class Handler(BaseHTTPRequestHandler):
    server_version='ProcessTwin/5.2'
    def log_message(self,format,*args):
        print('[%s] %s'%(self.log_date_time_string(),format%args))
    def response(self,status,payload):
        raw=json.dumps(payload,ensure_ascii=False,allow_nan=False).encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type','application/json; charset=utf-8')
        self.send_header('Cache-Control','no-store')
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Content-Length',str(len(raw)))
        self.end_headers();self.wfile.write(raw)
    def cookie(self):
        for chunk in self.headers.get('Cookie','').split(';'):
            if chunk.strip().startswith('processlab_session='):
                return chunk.strip().split('=',1)[1]
        return None
    def csrf_cookie(self):
        for chunk in self.headers.get('Cookie','').split(';'):
            if chunk.strip().startswith('processlab_csrf='): return chunk.strip().split('=',1)[1]
        return None
    def current_user(self):
        conn=db_connect()
        try:return authn.session_user(conn,self.cookie())
        finally:conn.close()
    def authorized(self):
        return self.current_user() is not None
    def csrf_valid(self):
        conn=db_connect()
        try:return authn.check_csrf(conn,self.cookie(),self.headers.get('X-CSRF-Token'))
        finally:conn.close()
    def deny(self,status=403,message='Недостаточно прав доступа'):
        return self.response(status,{'error':'forbidden' if status==403 else 'unauthorized','message':message})
    def audit(self,user,action,result='success',object_type=None,object_id=None,details=None):
        conn=db_connect()
        try:authn.audit(conn,user,action,result,object_type,object_id,details);conn.commit()
        finally:conn.close()
    def parse_json(self):
        typ=self.headers.get('Content-Type','').split(';')[0].strip()
        if typ!='application/json':raise ModelError('Требуется Content-Type: application/json')
        try: length=int(self.headers.get('Content-Length','-1'))
        except ValueError:raise ModelError('Некорректная длина запроса')
        if not 0<length<=MAX_BYTES:raise ModelError('Размер JSON должен быть от 1 байта до 1 МБ')
        try: return json.loads(self.rfile.read(length))
        except (UnicodeDecodeError,json.JSONDecodeError):raise ModelError('Некорректный JSON')
    def do_GET(self):
        parsed=urlsplit(self.path);route=parsed.path
        if route=='/api/v1/health':return self.response(200,{'status':'ok','version':'5.2','scope':'local'})
        if route=='/api/v1/session':
            user=self.current_user();csrf=self.csrf_cookie()
            conn=db_connect()
            try:valid_csrf=authn.check_csrf(conn,self.cookie(),csrf)
            finally:conn.close()
            return self.response(200,{'authenticated':bool(user),'user':user,'csrf_token':csrf if valid_csrf else None,'mode':'authenticated'})
        if route=='/api/v1/profile':
            user=self.current_user()
            if not user:return self.deny(401,'Сначала войдите в систему')
            return self.response(200,{'user':user})
        if route in ('/api/v1/assistant/status','/api/v1/assistant/conversations','/api/v1/assistant/history'):
            user=self.current_user()
            if not user:return self.deny(401,'Сначала войдите в систему')
            if user.get('must_change_password'):return self.deny(403,'Перед продолжением необходимо сменить временный пароль')
            if not authn.require_permission(user,'use_assistant'):return self.deny()
            conn=db_connect()
            try:
                if route=='/api/v1/assistant/status':return self.response(200,assistantn.assistant_status())
                if route=='/api/v1/assistant/conversations':
                    project_id='venio-c' if user.get('role')=='worker' else ('demo-preview' if user.get('demo_preview') else parse_qs(parsed.query).get('project_id',[None])[0])
                    return self.response(200,{'conversations':assistantn.list_conversations(conn,user['id'],project_id,user.get('role'),user.get('production_area'))})
                conversation_id=parse_qs(parsed.query).get('conversation_id',[''])[0]
                conversation=assistantn.get_conversation(conn,conversation_id,user['id'])
                if not assistantn.conversation_access_allowed(conversation,user):raise ModelError('Диалог не найден или недоступен')
                return self.response(200,{'messages':assistantn.list_messages(conn,conversation_id,user['id'])})
            except ModelError as exc:return self.response(404,{'error':'conversation_not_found','message':str(exc)})
            finally:conn.close()
        gate_user=self.current_user()
        if gate_user and gate_user.get('must_change_password') and route not in ('/api/v1/health','/api/v1/session','/api/v1/profile'):
            return self.deny(403,'Перед продолжением необходимо сменить временный пароль')
        required=authn.permission_for('GET',route)
        if required and gate_user and not authn.require_permission(gate_user,required):return self.deny()
        if route=='/api/v1/worker/area':
            user=self.current_user()
            if not user:return self.deny(401,'Сначала войдите в систему')
            if user.get('demo_preview'):
                return self.response(200,{'area':'Демонстрационный участок','operations':[],'available_areas':[],'message':'Демо-профиль работника использует тестовые данные. В тестовой модели участки не размечены.'})
            conn=db_connect()
            try:
                rows=conn.execute('SELECT payload FROM projects WHERE id=?',('venio-c',)).fetchone()
                if not rows:return self.response(200,{'area':user.get('production_area'),'operations':[],'message':'Основной проект не найден'})
                payload=json.loads(rows[0]);nodes=payload.get('model',{}).get('nodes',[]);area=user.get('production_area')
                operations=[{'id':n.get('id'),'name':n.get('name'),'cycle_s':n.get('cycle_s'),'workers':n.get('workers'),'defect_pct':n.get('defect_pct'),'evidence':n.get('evidence'),'standard':n.get('cycle_basis')} for n in nodes if n.get('production_area')==area or n.get('department')==area or n.get('area')==area]
                areas=sorted({str(n.get('production_area') or n.get('department') or n.get('area')) for n in nodes if n.get('production_area') or n.get('department') or n.get('area')})
                return self.response(200,{'area':area,'operations':operations,'available_areas':areas,'message':None if operations else 'В модели нет операций с таким явно указанным участком. Администратор должен назначить существующий участок; данные не подменялись.'})
            finally:conn.close()
        if route=='/api/v1/admin/areas':
            user=self.current_user()
            if not user:return self.deny(401,'Сначала войдите в систему')
            if user.get('real_role')!='admin' or user.get('demo_preview'):return self.deny()
            conn=db_connect()
            try:
                rows=conn.execute('SELECT payload FROM projects').fetchall();areas=set()
                for (raw,) in rows:
                    for n in json.loads(raw).get('model',{}).get('nodes',[]):
                        value=n.get('production_area') or n.get('department') or n.get('area')
                        if value:areas.add(str(value))
                return self.response(200,{'areas':sorted(areas)})
            finally:conn.close()
        if route=='/api/v1/admin/users':
            user=self.current_user()
            if not user:return self.deny(401,'Сначала войдите в систему')
            if user.get('real_role')!='admin' or user.get('demo_preview'):return self.deny()
            conn=db_connect()
            try:return self.response(200,{'users':authn.list_users(conn)})
            finally:conn.close()
        if route=='/api/v1/admin/audit':
            user=self.current_user()
            if not user:return self.deny(401,'Сначала войдите в систему')
            if user.get('real_role')!='admin' or user.get('demo_preview'):return self.deny()
            conn=db_connect()
            try:
                rows=conn.execute('SELECT id,user_id,username,action,object_type,object_id,result,details,created_at FROM audit_log ORDER BY id DESC LIMIT 500').fetchall()
                return self.response(200,{'entries':[dict(zip(('id','user_id','username','action','object_type','object_id','result','details','created_at'),r)) for r in rows]})
            finally:conn.close()
        if route=='/api/v1/projects':
            user=self.current_user()
            if not user:return self.deny(401,'Сначала войдите в систему')
            if user.get('demo_preview'):return self.response(200,{'projects':[{'id':'demo-preview','name':'Демонстрационная модель (тестовые данные)','product':'Синтетический пример','updated_at':None}]})
            return self.response(200,{'projects':list_projects()})
        if route=='/api/v1/workspace':
            user=self.current_user()
            if not user:return self.deny(401,'Сначала войдите в систему')
            if user.get('demo_preview'):
                requested=parse_qs(parsed.query).get('project_id',['demo-preview'])[0]
                if requested!='demo-preview':return self.deny(403,'Демо-профиль работает только с тестовой моделью')
                return self.response(200,demo_preview_workspace())
            if user['role']=='worker':return self.deny(403,'Работнику доступен только защищённый просмотр назначенного участка')
            try:project_id=parse_qs(parsed.query).get('project_id',['venio-c'])[0];saved=read_workspace(project_id)
            except ModelError as e:return self.response(400,{'error':'invalid_project_id','message':str(e)})
            if saved is None:return self.response(404,{'error':'project_not_found','message':'Проект не найден'})
            return self.response(200,saved)
        if route=='/api/v1/demo':
            user=self.current_user()
            if not user:return self.deny(401,'Сначала войдите в систему')
            if user.get('demo_preview'):return self.response(200,json.loads((DATA/'generic_example.json').read_text('utf-8')))
            return self.response(200,json.loads((DATA/'venio_factory.json').read_text('utf-8')))
        if route=='/api/v1/generic':
            user=self.current_user()
            if not user:return self.deny(401,'Сначала войдите в систему')
            if user.get('demo_preview'):return self.response(200,json.loads((DATA/'generic_example.json').read_text('utf-8')))
            return self.response(200,json.loads((DATA/'generic_example.json').read_text('utf-8')))
        if route in DIAGRAMS:
            user=self.current_user()
            if not user:return self.deny(401,'Сначала войдите в систему')
            if user['role']=='worker':return self.deny()
            raw=(ROOT/'diagrams'/DIAGRAMS[route]).read_bytes()
            self.send_response(200)
            self.send_header('Content-Type','image/svg+xml; charset=utf-8')
            self.send_header('Cache-Control','no-store')
            self.send_header('X-Content-Type-Options','nosniff')
            self.send_header('Content-Length',str(len(raw)))
            self.end_headers();self.wfile.write(raw);return
        name=FILES.get(route)
        if not name:return self.response(404,{'error':'not_found'})
        raw=(FRONT/name).read_bytes()
        self.send_response(200)
        self.send_header('Content-Type',{'index.html':'text/html; charset=utf-8','app.js':'application/javascript; charset=utf-8','styles.css':'text/css; charset=utf-8'}[name])
        self.send_header('Cache-Control','no-store')
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Content-Security-Policy',"default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; object-src 'none'; frame-ancestors 'none'")
        self.send_header('Content-Length',str(len(raw)));self.end_headers();self.wfile.write(raw)
    def do_POST(self):
        route=urlsplit(self.path).path
        if route=='/api/v1/login':
            try:body=self.parse_json()
            except ModelError as exc:return self.response(400,{'error':'invalid_input','message':str(exc)})
            if not isinstance(body,dict) or not isinstance(body.get('username'),str) or not isinstance(body.get('password'),str):return self.response(400,{'error':'invalid_input','message':'Введите логин и пароль'})
            conn=db_connect()
            try:
                user,error=authn.authenticate(conn,body['username'].strip(),body['password'],self.client_address[0])
                if error:return self.response(401,{'error':'login_failed','message':error})
                token,csrf=authn.create_session(conn,user['id'])
            finally:conn.close()
            raw=json.dumps({'authenticated':True,'user':user,'csrf_token':csrf},ensure_ascii=False).encode('utf-8')
            self.send_response(200)
            self.send_header('Set-Cookie',f'processlab_session={token}; HttpOnly; SameSite=Strict; Path=/; Max-Age={authn.SESSION_TTL}')
            self.send_header('Set-Cookie',f'processlab_csrf={csrf}; SameSite=Strict; Path=/; Max-Age={authn.SESSION_TTL}')
            self.send_header('Content-Type','application/json; charset=utf-8');self.send_header('Cache-Control','no-store');self.send_header('X-Content-Type-Options','nosniff');self.send_header('Content-Length',str(len(raw)));self.end_headers();self.wfile.write(raw);return
        if route=='/api/v1/password/forgot':
            try:body=self.parse_json()
            except ModelError as exc:return self.response(400,{'error':'invalid_input','message':str(exc)})
            # Почтовый транспорт не настроен: не сообщайте, что письмо было отправлено.
            return self.response(200,{'accepted':True,'message':'Если почта подключена, инструкции будут отправлены. Сейчас восстановление доступно через администратора.'})
        if not self.authorized():return self.deny(401,'Сначала войдите в систему')
        if not self.csrf_valid():return self.deny(403,'Проверка безопасности запроса не пройдена')
        current=self.current_user()
        if route=='/api/v1/demo-preview/start':
            if not current or current.get('real_role')!='admin' or current.get('demo_preview'):return self.deny()
            try:body=self.parse_json();role=body.get('role')
            except ModelError as exc:return self.response(400,{'error':'invalid_input','message':str(exc)})
            if role not in ('manager','analyst','worker','observer'):return self.response(422,{'error':'invalid_role','message':'Недопустимый демонстрационный профиль'})
            conn=db_connect()
            try:conn.execute('UPDATE auth_sessions SET demo_role=? WHERE token_hash=?',(role,authn.token_hash(self.cookie())));authn.audit(conn,current,'demo_profile_started',object_type='demo_profile',object_id=role);conn.commit()
            finally:conn.close()
            return self.response(200,{'started':True,'role':role,'data_scope':'synthetic_demo_only'})
        if route=='/api/v1/demo-preview/stop':
            if not current or current.get('real_role')!='admin' or not current.get('demo_preview'):return self.deny()
            conn=db_connect()
            try:conn.execute('UPDATE auth_sessions SET demo_role=NULL WHERE token_hash=?',(authn.token_hash(self.cookie()),));authn.audit(conn,current,'demo_profile_stopped',object_type='demo_profile');conn.commit()
            finally:conn.close()
            return self.response(200,{'stopped':True})
        if current and current.get('must_change_password') and route not in ('/api/v1/password/change','/api/v1/logout'):
            return self.deny(403,'Перед продолжением необходимо сменить временный пароль')
        required=authn.permission_for('POST',route)
        if required and current and not authn.require_permission(current,required):return self.deny()
        if current and current.get('demo_preview') and route not in ('/api/v1/demo-preview/stop','/api/v1/logout','/api/v1/assistant','/api/v1/assistant/conversations','/api/v1/assistant/conversations/delete','/api/v1/validate','/api/v1/simulate','/api/v1/compare','/api/v1/scenarios','/api/v1/sensitivity','/api/v1/analysis','/api/v1/kpi-passport','/api/v1/scenario-report'):
            return self.deny(403,'Демонстрационный профиль работает только с тестовыми данными и не сохраняет изменения')
        if route=='/api/v1/assistant/conversations':
            if not current or not authn.require_permission(current,'use_assistant'):return self.deny()
            try:
                body=self.parse_json()
                if not isinstance(body,dict):raise ModelError('Ожидается объект запроса')
                conn=db_connect()
                try:
                    conversation=assistantn.create_conversation(conn,current,body.get('project_id') or 'venio-c')
                finally:conn.close()
                return self.response(201,{'conversation':conversation})
            except ModelError as exc:return self.response(422,{'error':'conversation_error','message':str(exc)})
        if route=='/api/v1/assistant/conversations/delete':
            if not current or not authn.require_permission(current,'use_assistant'):return self.deny()
            try:
                body=self.parse_json();conversation_id=body.get('conversation_id') if isinstance(body,dict) else None
                conn=db_connect()
                try:
                    conversation=assistantn.get_conversation(conn,conversation_id,current['id'])
                    if not assistantn.conversation_access_allowed(conversation,current):return self.response(404,{'error':'conversation_not_found','message':'Диалог не найден или недоступен'})
                    deleted=assistantn.delete_conversation(conn,conversation_id,current['id'])
                finally:conn.close()
                if not deleted:return self.response(404,{'error':'conversation_not_found','message':'Диалог не найден или недоступен'})
                return self.response(200,{'deleted':True})
            except ModelError as exc:return self.response(422,{'error':'conversation_error','message':str(exc)})
        if route=='/api/v1/password/change':
            try:
                body=self.parse_json();old=body.get('old_password','');new=body.get('new_password','');confirm=body.get('confirm_password','')
                if not all(isinstance(x,str) for x in (old,new,confirm)):raise ModelError('Заполните все поля')
                if new!=confirm:raise ModelError('Новый пароль и подтверждение не совпадают')
                if old==new:raise ModelError('Новый пароль должен отличаться от старого')
                if not authn.password_valid(new):raise ModelError('Пароль должен содержать 12–128 символов, буквы и цифры')
                conn=db_connect()
                try:
                    row=conn.execute('SELECT password_hash FROM users WHERE id=?',(current['id'],)).fetchone()
                    if not row or not authn.verify_password(row[0],old):raise ModelError('Старый пароль указан неверно')
                    conn.execute('UPDATE users SET password_hash=?,must_change_password=0,password_changed_at=? WHERE id=?',(authn.hash_password(new),authn.utcnow(),current['id']))
                    conn.execute('DELETE FROM auth_sessions WHERE user_id=? AND token_hash<>?',(current['id'],authn.token_hash(self.cookie())))
                    authn.audit(conn,current,'password_changed',object_type='user',object_id=current['id']);conn.commit()
                finally:conn.close()
                return self.response(200,{'changed':True,'message':'Пароль успешно изменён. Остальные активные сессии завершены.'})
            except (ModelError,ValueError) as exc:return self.response(422,{'error':'password_change_failed','message':str(exc)})
        if route.startswith('/api/v1/admin/'):
            if not current or current.get('real_role')!='admin' or current.get('demo_preview'):return self.deny()
            try:body=self.parse_json()
            except ModelError as exc:return self.response(400,{'error':'invalid_input','message':str(exc)})
            conn=db_connect()
            try:
                if route=='/api/v1/admin/users/create':
                    name=str(body.get('full_name','')).strip();username=str(body.get('username','')).strip();email=(str(body.get('email','')).strip() or None);role=body.get('role');area=(str(body.get('production_area') or '').strip() or None);password=body.get('temporary_password','')
                    if not name or len(name)>160 or not username or len(username)>80 or role not in authn.ROLES or (area and len(area)>120):raise ModelError('Проверьте ФИО, логин, роль и название участка')
                    if email and not re.fullmatch(r'[^@\s]+@[^@\s]+\.[^@\s]+',email):raise ModelError('Проверьте адрес электронной почты')
                    if not authn.password_valid(password):raise ModelError('Временный пароль должен содержать 12–128 символов, буквы и цифры')
                    cur=conn.execute('INSERT INTO users(full_name,username,email,role,production_area,password_hash,is_active,must_change_password,created_at,password_changed_at) VALUES(?,?,?,?,?,?,1,1,?,?)',(name,username,email,role,area,authn.hash_password(password),authn.utcnow(),authn.utcnow()))
                    authn.audit(conn,current,'user_created',object_type='user',object_id=cur.lastrowid);conn.commit()
                    return self.response(201,{'created':True,'user_id':cur.lastrowid,'message':'Пользователь создан. При первом входе потребуется сменить временный пароль.'})
                if route=='/api/v1/admin/users/update':
                    uid=int(body.get('user_id'));role=body.get('role');active=body.get('is_active')
                    if role not in authn.ROLES:raise ModelError('Неизвестная роль')
                    existing=conn.execute('SELECT is_active,role FROM users WHERE id=?',(uid,)).fetchone()
                    if not existing:raise ModelError('Пользователь не найден')
                    new_name=str(body.get('full_name','')).strip();new_email=str(body.get('email','')).strip() or None;new_area=str(body.get('production_area') or '').strip() or None
                    if not new_name or len(new_name)>160 or (new_area and len(new_area)>120):raise ModelError('Проверьте ФИО и название участка')
                    if new_email and not re.fullmatch(r'[^@\s]+@[^@\s]+\.[^@\s]+',new_email):raise ModelError('Проверьте адрес электронной почты')
                    effective_active=existing[0] if active is None else (1 if active is True else 0)
                    authn.last_admin_guard(conn,uid,new_role=role,deactivate=(effective_active==0))
                    conn.execute('UPDATE users SET full_name=?,email=?,role=?,production_area=?,is_active=? WHERE id=?',(new_name,new_email,role,new_area,effective_active,uid))
                    conn.execute('DELETE FROM auth_sessions WHERE user_id=? AND user_id<>?',(uid,current['id']))
                    authn.audit(conn,current,'role_changed' if existing[1]!=role else 'user_updated',object_type='user',object_id=uid);conn.commit()
                    return self.response(200,{'updated':True})
                if route=='/api/v1/admin/users/block':
                    uid=int(body.get('user_id'));blocked=bool(body.get('blocked'));exists=conn.execute('SELECT role FROM users WHERE id=?',(uid,)).fetchone()
                    if not exists:raise ModelError('Пользователь не найден')
                    authn.last_admin_guard(conn,uid,deactivate=blocked)
                    conn.execute('UPDATE users SET is_active=? WHERE id=?',(0 if blocked else 1,uid))
                    if blocked:conn.execute('DELETE FROM auth_sessions WHERE user_id=?',(uid,))
                    authn.audit(conn,current,'user_blocked' if blocked else 'user_unblocked',object_type='user',object_id=uid);conn.commit()
                    return self.response(200,{'updated':True})
                if route=='/api/v1/admin/users/reset-password':
                    uid=int(body.get('user_id'));temp=body.get('temporary_password','')
                    if not conn.execute('SELECT 1 FROM users WHERE id=?',(uid,)).fetchone():raise ModelError('Пользователь не найден')
                    if not authn.password_valid(temp):raise ModelError('Временный пароль должен содержать 12–128 символов, буквы и цифры')
                    conn.execute('UPDATE users SET password_hash=?,must_change_password=1,password_changed_at=?,failed_attempts=0,locked_until=NULL WHERE id=?',(authn.hash_password(temp),authn.utcnow(),uid))
                    conn.execute('DELETE FROM auth_sessions WHERE user_id=?',(uid,))
                    authn.audit(conn,current,'password_reset',object_type='user',object_id=uid);conn.commit()
                    return self.response(200,{'reset':True,'message':'Временный пароль установлен. Пользователь должен сменить его при входе.'})
            except (ValueError,TypeError,KeyError,sqlite3.IntegrityError,ModelError) as exc:
                return self.response(422,{'error':'admin_action_failed','message':str(exc) if isinstance(exc,(ModelError,ValueError)) else 'Не удалось выполнить операцию. Проверьте уникальность логина и почты.'})
            finally:conn.close()
            return self.response(404,{'error':'not_found'})
        if route=='/api/v1/logout':
            conn=db_connect()
            try:
                authn.audit(conn,current,'logout',object_type='session');conn.execute('DELETE FROM auth_sessions WHERE token_hash=?',(authn.token_hash(self.cookie()),));conn.commit()
            finally:conn.close()
            raw=b'{"authenticated":false}'
            self.send_response(200)
            self.send_header('Set-Cookie','processlab_session=; Path=/; HttpOnly; SameSite=Strict; Max-Age=0')
            self.send_header('Set-Cookie','processlab_csrf=; Path=/; SameSite=Strict; Max-Age=0')
            self.send_header('Content-Type','application/json')
            self.send_header('Content-Length',str(len(raw)))
            self.end_headers();self.wfile.write(raw);return
        if route=='/api/v1/workspace':
            try:
                body=self.parse_json(); write_workspace(body)
                self.audit(current,'scenario_catalog_saved' if body.get('scenario_catalog') else 'workspace_saved',object_type='project',object_id=body.get('project_id','venio-c'))
                return self.response(200,{'saved':True,'storage':'sqlite'})
            except (ModelError,KeyError,TypeError,ValueError) as e:
                return self.response(422,{'error':'invalid_workspace','message':str(e)})
        if route in ('/api/v1/projects/create','/api/v1/projects/duplicate','/api/v1/projects/delete','/api/v1/projects/import'):
            try:
                body=self.parse_json()
                if not isinstance(body,dict):raise ModelError('Ожидается объект запроса')
                if route.endswith('/create'):
                    model=json.loads((DATA/'generic_example.json').read_text('utf-8'))
                    payload=create_project(model,body.get('name'),body.get('product',''))
                elif route.endswith('/duplicate'):
                    payload=duplicate_project(body.get('project_id'),body.get('name'))
                elif route.endswith('/import'):
                    model=body.get('model');baseline=body.get('baseline');tools=body.get('tools')
                    if not isinstance(model,dict) or model.get('schema_version')!=4:raise ModelError('schema_version: поддерживается версия 4')
                    validate(model)
                    if baseline is not None:validate(baseline)
                    payload=create_project(model,body.get('name') or model.get('name'),body.get('product') or model.get('product',''),baseline=baseline,tools=tools)
                else:
                    project_id=valid_project_id(body.get('project_id'))
                    if project_id=='venio-c':raise ModelError('Демонстрационный проект VENIO-C нельзя удалить')
                    conn=db_connect()
                    try:
                        cur=conn.execute('DELETE FROM projects WHERE id=?',(project_id,));conn.commit()
                        if not cur.rowcount:raise ModelError('Проект не найден')
                        authn.audit(conn,current,'project_deleted',object_type='project',object_id=project_id);conn.commit()
                    finally:conn.close()
                    return self.response(200,{'deleted':True,'project_id':project_id})
                self.audit(current,'project_created' if route.endswith(('/create','/duplicate','/import')) else 'project_deleted',object_type='project',object_id=payload.get('project_id') if 'payload' in locals() else body.get('project_id'))
                return self.response(201,{'project':{'id':payload['project_id'],'name':payload['project_name'],'product':payload['project_product']}})
            except (ModelError,KeyError,TypeError,ValueError) as e:
                return self.response(422,{'error':'invalid_project','message':str(e)})
        if route=='/api/v1/assistant':
            if not current or not authn.require_permission(current,'use_assistant'):return self.deny()
            try:
                body=self.parse_json()
                if not isinstance(body,dict):raise ModelError('Ожидается объект запроса')
                question=assistantn._safe_text(body.get('question',''),maximum=10000)
                conn=db_connect()
                try:
                    conversation_id=body.get('conversation_id')
                    if conversation_id:
                        conversation=assistantn.get_conversation(conn,conversation_id,current['id'])
                        if not assistantn.conversation_access_allowed(conversation,current):raise ModelError('Диалог не найден или недоступен')
                    else:
                        conversation=assistantn.create_conversation(conn,current,body.get('project_id') or 'venio-c')
                    if current.get('role')=='worker':
                        # Доступ работника всегда ограничивается явно назначенным участком основного проекта.
                        workspace=read_workspace('venio-c')
                    elif current.get('demo_preview'):
                        workspace=demo_preview_workspace()
                        workspace['project_id']='demo-preview'
                    else:
                        workspace=read_workspace(conversation['project_id'])
                    if workspace is None:raise ModelError('Модель проекта не найдена')
                    workspace['project_id']=conversation['project_id']
                    workspace.setdefault('project_name',workspace.get('model',{}).get('name'))
                    history=assistantn.list_messages(conn,conversation['id'],current['id'])
                finally:conn.close()
                answer=assistantn.run_chat(current,workspace,history,question)
                conn=db_connect()
                try:
                    assistantn.store_exchange(conn,conversation,question,answer)
                    authn.audit(conn,current,'assistant_message',object_type='assistant_conversation',object_id=conversation['id'])
                    conn.commit()
                finally:conn.close()
                return self.response(200,{'conversation_id':conversation['id'],'answer':answer,'model':assistantn.config()['model'],'provider':assistantn.config()['provider'],'mode':'qwen_with_project_tools'})
            except ModelError as exc:return self.response(422,{'error':'assistant_error','message':str(exc)})
            except RuntimeError as exc:
                status=503 if not assistantn.assistant_status()['configured'] else 502
                self.audit(current,'assistant_request_failed',result='failure',object_type='assistant',details='provider_error')
                return self.response(status,{'error':'qwen_not_configured' if status==503 else 'qwen_unavailable','message':str(exc)})
        if route not in ('/api/v1/validate','/api/v1/simulate','/api/v1/compare','/api/v1/scenarios','/api/v1/sensitivity','/api/v1/analysis','/api/v1/kpi-passport','/api/v1/scenario-report'):
            return self.response(404,{'error':'not_found'})
        try:
            body=self.parse_json()
            if route=='/api/v1/compare':
                result=compare(body['baseline'],body['scenario'])
            elif route=='/api/v1/scenarios':
                result=compare_many(body['baseline'],body['scenarios'])
            elif route=='/api/v1/sensitivity':
                result=sensitivity(body['model'],body['parameter'],body['start'],body['end'],body.get('steps',5),body.get('operation_id'))
            elif route=='/api/v1/analysis':
                validate(body['model'])
                baseline=body.get('baseline')
                if baseline is not None:validate(baseline)
                scenarios=body.get('scenarios')
                if scenarios is not None:
                    if not isinstance(scenarios,dict) or len(scenarios)>8:raise ModelError('Некорректный список сценариев')
                    for scenario in scenarios.values():validate(scenario)
                result=decision_support(body['model'],baseline=baseline,scenarios=scenarios)
            elif route=='/api/v1/kpi-passport':
                validate(body['model']); result=kpi_passport(body['model'],simulate(body['model']),body['key'])
            elif route=='/api/v1/scenario-report':
                result=scenario_report(body['baseline'],body['scenarios'],body.get('problem',''))
            elif route=='/api/v1/validate':
                if not isinstance(body,dict) or body.get('schema_version')!=4:raise ModelError('schema_version: поддерживается версия 4')
                g=validate(body);result={'valid':True,'nodes':len(g['nodes']),'edges':len(g['edges'])}
            else:result=simulate(body)
            self.response(200,result)
        except (ModelError,KeyError,TypeError,ValueError) as e:
            self.response(422,{'error':'invalid_model','message':str(e)})
        except Exception as e:
            self.log_error('Failure: %s',e)
            self.response(500,{'error':'internal_error','message':'Внутренняя ошибка симулятора'})

def main():
    import argparse
    p=argparse.ArgumentParser(description='Цифровая фабрика — локальный сервер')
    p.add_argument('--host',default='127.0.0.1');p.add_argument('--port',type=int,default=8765)
    a=p.parse_args()
    if a.host not in ('127.0.0.1','localhost','::1'):
        p.error('Публичный хост запрещён: демонстрационная авторизация не предназначена для интернета')
    print('Цифровая фабрика 5.2: http://%s:%d/'%(a.host,a.port))
    print('Первого администратора задайте через PROCESSLAB_BOOTSTRAP_ADMIN_LOGIN и PROCESSLAB_BOOTSTRAP_ADMIN_PASSWORD.')
    server=ThreadingHTTPServer((a.host,a.port),Handler)
    try:server.serve_forever()
    except KeyboardInterrupt:pass
    finally:server.server_close()
if __name__=='__main__':main()
