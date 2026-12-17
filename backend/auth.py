"""Авторизация, сессии, RBAC и аудит на основе SQLite в PROCESS LAB."""
from __future__ import annotations
import hashlib, hmac, os, secrets, sqlite3, time
from datetime import datetime, timezone
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError, VerificationError

ROLES = {
    'admin': 'Администратор', 'manager': 'Руководитель фабрики',
    'analyst': 'Аналитик', 'worker': 'Работник производства', 'observer': 'Наблюдатель'
}
PERMISSIONS = {
    'admin': {'*'},
    'manager': {'view_all','view_kpi','view_maps','view_analysis','use_assistant','compare_scenarios','create_reports','view_reports'},
    'analyst': {'view_all','view_kpi','view_maps','view_analysis','use_assistant','compare_scenarios','edit_model','create_scenarios','manage_projects','sensitivity','create_reports','view_reports'},
    'worker': {'use_assistant','view_area','view_kpi_area','view_map_area','view_recommendations'},
    'observer': {'view_all','view_kpi','view_maps','view_analysis','use_assistant','compare_scenarios','view_reports'}
}
PH = PasswordHasher(time_cost=3, memory_cost=65536, parallelism=2)
DUMMY_HASH = PH.hash('DummyPassword2026!')
SESSION_TTL = 8 * 60 * 60
MAX_LOGIN_FAILURES = 8
LOCK_SECONDS = 15 * 60

def utcnow(): return datetime.now(timezone.utc).isoformat(timespec='seconds')
def token_hash(token): return hashlib.sha256(token.encode()).hexdigest()
def password_valid(password):
    return isinstance(password,str) and 12 <= len(password) <= 128 and any(c.isalpha() for c in password) and any(c.isdigit() for c in password)
def hash_password(password):
    if not password_valid(password): raise ValueError('Пароль должен содержать 12–128 символов, буквы и цифры')
    return PH.hash(password)
def verify_password(encoded,password):
    try: return PH.verify(encoded,password)
    except (VerifyMismatchError,VerificationError,TypeError): return False

def init_auth(conn):
    conn.executescript('''
    CREATE TABLE IF NOT EXISTS users(
      id INTEGER PRIMARY KEY AUTOINCREMENT, full_name TEXT NOT NULL, username TEXT NOT NULL UNIQUE COLLATE NOCASE,
      email TEXT UNIQUE COLLATE NOCASE, role TEXT NOT NULL CHECK(role IN ('admin','manager','analyst','worker','observer')),
      production_area TEXT, password_hash TEXT NOT NULL, is_active INTEGER NOT NULL DEFAULT 1,
      must_change_password INTEGER NOT NULL DEFAULT 0, failed_attempts INTEGER NOT NULL DEFAULT 0,
      locked_until REAL, created_at TEXT NOT NULL, last_login_at TEXT, password_changed_at TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS auth_sessions(
      token_hash TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
      csrf_hash TEXT NOT NULL, created_at TEXT NOT NULL, expires_at REAL NOT NULL, last_seen_at TEXT NOT NULL, demo_role TEXT
    );
    CREATE TABLE IF NOT EXISTS audit_log(
      id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, username TEXT, action TEXT NOT NULL,
      object_type TEXT, object_id TEXT, result TEXT NOT NULL, details TEXT, created_at TEXT NOT NULL
    );
    CREATE INDEX IF NOT EXISTS idx_audit_created ON audit_log(created_at DESC);
    CREATE INDEX IF NOT EXISTS idx_sessions_user ON auth_sessions(user_id);
    ''')
    columns={row[1] for row in conn.execute('PRAGMA table_info(auth_sessions)')}
    if 'demo_role' not in columns: conn.execute('ALTER TABLE auth_sessions ADD COLUMN demo_role TEXT')
    conn.commit()

def audit(conn,user,action,result='success',object_type=None,object_id=None,details=None):
    conn.execute('INSERT INTO audit_log(user_id,username,action,object_type,object_id,result,details,created_at) VALUES(?,?,?,?,?,?,?,?)',
      (user.get('id') if user else None,user.get('username') if user else None,action,object_type,str(object_id) if object_id is not None else None,result,details,utcnow()))

def bootstrap_admin(conn):
    if conn.execute('SELECT COUNT(*) FROM users').fetchone()[0]: return False
    username=os.environ.get('PROCESSLAB_BOOTSTRAP_ADMIN_LOGIN','').strip()
    password=os.environ.get('PROCESSLAB_BOOTSTRAP_ADMIN_PASSWORD','')
    full_name=os.environ.get('PROCESSLAB_BOOTSTRAP_ADMIN_NAME','Системный администратор').strip()
    if not username or not password: return False
    if not password_valid(password): raise RuntimeError('PROCESSLAB_BOOTSTRAP_ADMIN_PASSWORD должен содержать 12–128 символов, буквы и цифры')
    conn.execute("INSERT INTO users(full_name,username,role,password_hash,is_active,must_change_password,created_at,password_changed_at) VALUES(?,?,'admin',?,1,0,?,?)",(full_name,username,hash_password(password),utcnow(),utcnow()))
    audit(conn,{'id':None,'username':username},'bootstrap_admin_created',object_type='user',object_id=username)
    conn.commit(); return True

def authenticate(conn,username,password,ip):
    row=conn.execute('SELECT id,full_name,username,email,role,production_area,is_active,must_change_password,failed_attempts,locked_until,password_hash FROM users WHERE username=? COLLATE NOCASE OR email=? COLLATE NOCASE',(username,username)).fetchone()
    now=time.time()
    if not row:
        verify_password(DUMMY_HASH,password)
        audit(conn,None,'login','failure',object_type='account',object_id='unknown',details='invalid_credentials');conn.commit();return None,'Неверный логин или пароль'
    uid,name,login,email,role,area,active,must_change,failures,locked,encoded=row
    user={'id':uid,'username':login}
    if not active:
        audit(conn,user,'login','failure',object_type='account',object_id=uid,details='inactive');conn.commit();return None,'Учётная запись заблокирована'
    if locked and locked>now:
        audit(conn,user,'login','failure',object_type='account',object_id=uid,details='temporarily_locked');conn.commit();return None,'Слишком много попыток. Повторите позже.'
    if not verify_password(encoded,password):
        failures+=1; lock_until=now+LOCK_SECONDS if failures>=MAX_LOGIN_FAILURES else None
        conn.execute('UPDATE users SET failed_attempts=?,locked_until=? WHERE id=?',(failures,lock_until,uid))
        audit(conn,user,'login','failure',object_type='account',object_id=uid,details='invalid_credentials');conn.commit()
        return None,'Неверный логин или пароль'
    conn.execute('UPDATE users SET failed_attempts=0,locked_until=NULL,last_login_at=? WHERE id=?',(utcnow(),uid))
    audit(conn,user,'login','success',object_type='account',object_id=uid);conn.commit()
    return {'id':uid,'full_name':name,'username':login,'email':email,'role':role,'role_label':ROLES[role],'production_area':area,'must_change_password':bool(must_change)},None

def create_session(conn,user_id):
    token=secrets.token_urlsafe(40);csrf=secrets.token_urlsafe(32);now=time.time()
    conn.execute('INSERT INTO auth_sessions(token_hash,user_id,csrf_hash,created_at,expires_at,last_seen_at) VALUES(?,?,?,?,?,?)',(token_hash(token),user_id,token_hash(csrf),utcnow(),now+SESSION_TTL,utcnow()));conn.commit()
    return token,csrf

def session_user(conn,token):
    if not token:return None
    row=conn.execute('SELECT s.user_id,s.expires_at,s.demo_role,u.id,u.full_name,u.username,u.email,u.role,u.production_area,u.is_active,u.must_change_password FROM auth_sessions s JOIN users u ON u.id=s.user_id WHERE s.token_hash=?',(token_hash(token),)).fetchone()
    if not row:return None
    uid,expires,demo_role,*fields=row
    if expires<time.time() or not fields[6]:
        conn.execute('DELETE FROM auth_sessions WHERE token_hash=?',(token_hash(token),));conn.commit();return None
    real_role=fields[4];role=demo_role or real_role
    return {'id':fields[0],'full_name':fields[1],'username':fields[2],'email':fields[3],'role':role,'role_label':ROLES[role],'real_role':real_role,'production_area':fields[5],'must_change_password':bool(fields[7]),'demo_preview':bool(demo_role)}

def check_csrf(conn,token,csrf):
    if not token or not csrf:return False
    row=conn.execute('SELECT csrf_hash FROM auth_sessions WHERE token_hash=? AND expires_at>?',(token_hash(token),time.time())).fetchone()
    return bool(row and hmac.compare_digest(row[0],token_hash(csrf)))

def can(user,permission):
    if not user:return False
    perms=PERMISSIONS.get(user['role'],set())
    return '*' in perms or permission in perms

def require_permission(user,permission): return user and (user['role']=='admin' or can(user,permission))

ROUTE_PERMISSIONS = {
 ('GET','/api/v1/assistant/status'):'use_assistant', ('GET','/api/v1/assistant/conversations'):'use_assistant',
 ('GET','/api/v1/assistant/history'):'use_assistant',
 ('GET','/api/v1/projects'):'view_all', ('GET','/api/v1/workspace'):'view_all',
 ('GET','/api/v1/demo'):'view_all', ('GET','/api/v1/generic'):'edit_model',
 ('GET','/api/v1/worker/area'):'view_area',
 ('POST','/api/v1/workspace'):'edit_model',
 ('POST','/api/v1/projects/create'):'create_scenarios', ('POST','/api/v1/projects/duplicate'):'create_scenarios',
 ('POST','/api/v1/projects/import'):'create_scenarios', ('POST','/api/v1/projects/delete'):'manage_projects',
 ('POST','/api/v1/assistant'):'use_assistant', ('POST','/api/v1/assistant/conversations'):'use_assistant',
 ('POST','/api/v1/assistant/conversations/delete'):'use_assistant', ('POST','/api/v1/validate'):'compare_scenarios',
 ('POST','/api/v1/simulate'):'compare_scenarios', ('POST','/api/v1/compare'):'compare_scenarios',
 ('POST','/api/v1/scenarios'):'compare_scenarios', ('POST','/api/v1/sensitivity'):'sensitivity',
 ('POST','/api/v1/analysis'):'view_analysis', ('POST','/api/v1/kpi-passport'):'view_kpi',
 ('POST','/api/v1/scenario-report'):'create_reports',
}
def permission_for(method,route): return ROUTE_PERMISSIONS.get((method,route))

def list_users(conn):
    return [dict(zip(('id','full_name','username','email','role','production_area','is_active','created_at','last_login_at'),r)) | {'role_label':ROLES[r[4]]} for r in conn.execute('SELECT id,full_name,username,email,role,production_area,is_active,created_at,last_login_at FROM users ORDER BY full_name COLLATE NOCASE')]

def last_admin_guard(conn,user_id,new_role=None,deactivate=False):
    row=conn.execute('SELECT role,is_active FROM users WHERE id=?',(user_id,)).fetchone()
    if not row:return False
    is_admin=row[0]=='admin' and row[1]
    remains_admin=(new_role in (None,'admin')) and not deactivate
    if is_admin and not remains_admin:
        count=conn.execute("SELECT COUNT(*) FROM users WHERE role='admin' AND is_active=1").fetchone()[0]
        if count<=1:raise ValueError('Нельзя изменить или заблокировать последнего действующего администратора')
    return True
