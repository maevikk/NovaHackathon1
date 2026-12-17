"""Диагностика интеграции PROCESS LAB.

Для обычной проверки достаточно стандартной библиотеки Python:
    python3 tests/browser_smoke.py

Полная браузерная проверка является необязательной и доступна при установленном Playwright и Chromium:
    python3 tests/browser_smoke.py --browser
"""
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request

ROOT=Path(__file__).resolve().parents[1]


def serve():
    sock=socket.socket();sock.bind(('127.0.0.1',0)); port=sock.getsockname()[1];sock.close()
    dbtemp=tempfile.TemporaryDirectory(prefix='processlab-browser-')
    env=os.environ.copy();env['PROCESSLAB_DB_PATH']=str(Path(dbtemp.name)/'browser.sqlite');env['PROCESSLAB_BOOTSTRAP_ADMIN_LOGIN']='admin';env['PROCESSLAB_BOOTSTRAP_ADMIN_PASSWORD']='AdminPass2026Secure!';env['PROCESSLAB_BOOTSTRAP_ADMIN_NAME']='Администратор';env.pop('QWEN_API_KEY',None);env.pop('DASHSCOPE_API_KEY',None);env['LLM_PROVIDER']='ollama';env['OLLAMA_BASE_URL']='http://127.0.0.1:11434';env['OLLAMA_MODEL']='qwen3.5:4b'
    proc=subprocess.Popen([sys.executable,'-m','backend.server','--port',str(port)],cwd=ROOT,env=env,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)
    proc._processlab_dbtemp=dbtemp
    for _ in range(60):
        try:
            urllib.request.urlopen(f'http://127.0.0.1:{port}/api/v1/health',timeout=.3)
            return proc,f'http://127.0.0.1:{port}/'
        except Exception:
            time.sleep(.1)
    proc.terminate();raise AssertionError('server did not start')

def stop_server(proc):
    proc.terminate()
    try:proc.wait(timeout=5)
    except subprocess.TimeoutExpired:proc.kill()
    if getattr(proc,'_processlab_dbtemp',None):proc._processlab_dbtemp.cleanup()


def run_browser():
    # Выполняйте импорт динамически, чтобы VS Code не отмечал необязательный пакет как неразрешённую зависимость.
    import importlib
    try:
        sync_playwright = importlib.import_module("playwright.sync_api").sync_playwright
    except ModuleNotFoundError as exc:
        raise RuntimeError("Не установлен необязательный Playwright. Для полной браузерной проверки: python3 -m pip install playwright && python3 -m playwright install chromium") from exc
    proc,url=serve()
    try:
        with sync_playwright() as pw:
            # Стандартное расположение Chromium для Playwright подходит для macOS, Windows и Linux.
            if sys.platform.startswith('linux') and Path('/usr/bin/chromium').exists():
                browser=pw.chromium.launch(headless=True,executable_path='/usr/bin/chromium',args=['--no-sandbox','--disable-dev-shm-usage'])
            else:
                browser=pw.chromium.launch(headless=True)
            # В этой среде Chromium запрещает переходы по HTTP согласно политике безопасности.
            # Загрузите исходные HTML/CSS/JS проекта непосредственно, а API-запросы
            # направляйте на реальный локальный сервер Python через инструментированный мост.
            import http.cookiejar,urllib.error
            html=(ROOT/'frontend/index.html').read_text('utf-8')
            css=(ROOT/'frontend/styles.css').read_text('utf-8')
            js=(ROOT/'frontend/app.js').read_text('utf-8')
            html=html.replace('<link rel="stylesheet" href="/styles.css">','<style>'+css+'</style>')
            html=html.replace('<script src="/app.js" defer></script>', '<script>window.fetch=async (endpoint,options={})=>{const result=await window.__realBackend(endpoint,options);return {ok:result.status>=200&&result.status<300,status:result.status,json:async()=>JSON.parse(result.body)};};</script><script>'+js+'</script>' )
            def install_page(page):
                jar=http.cookiejar.CookieJar()
                opener=urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
                def request_backend(source,endpoint,options):
                    payload=options.get('body')
                    headers=dict(options.get('headers') or {})
                    if payload is not None: headers.setdefault('Content-Type','application/json')
                    req=urllib.request.Request(url+endpoint.lstrip('/'),data=payload.encode('utf-8') if payload is not None else None,headers=headers)
                    try:response=opener.open(req,timeout=10)
                    except urllib.error.HTTPError as exc:response=exc
                    status=response.status
                    api_replies.append((options.get('method','GET'),endpoint.rsplit('/',1)[-1],status))
                    return {'status':status,'body':response.read().decode('utf-8')}
                page.expose_binding('__realBackend',request_backend)
                page.set_content(html,wait_until='load')
            page=browser.new_page(viewport={'width':1440,'height':900},accept_downloads=True)
            page.set_default_timeout(10000)
            errors=[];failed=[];api_replies=[]
            page.on('pageerror',lambda e: errors.append(str(e)))
            page.on('console',lambda e: failed.append(e.text) if e.type=='error' else None)
            install_page(page)
            page.locator('#username').fill('admin');page.locator('#password').fill('AdminPass2026Secure!');page.locator('#login-form button[type=submit]').click()
            page.locator('.sidebar').wait_for(timeout=20000)
            shots_dir=ROOT/'screenshots'
            shots_dir.mkdir(exist_ok=True)
            page.evaluate("() => { document.documentElement.style.scrollBehavior='auto'; document.documentElement.scrollTop=0; document.body.scrollTop=0; window.scrollTo({top:0,left:0,behavior:'instant'}); }"); page.wait_for_timeout(120)
            page.screenshot(path=str(shots_dir/'01-overview-1440.png'),full_page=True)
            assert 'ЦИФРОВАЯ ФАБРИКА' in page.locator('.sidebar').inner_text()
            # Визуальный контракт утверждённого промышленного оформления: графитовая навигация, сдержанный жёлтый знак бренда
            # и читаемая вторичная типографика на светлой рабочей поверхности.
            visual=page.evaluate("""() => ({
              sidebar:getComputedStyle(document.querySelector('.sidebar')).backgroundColor,
              brand:getComputedStyle(document.querySelector('.brand-mark')).backgroundColor,
              canvas:getComputedStyle(document.querySelector('.main')).backgroundColor,
              cardSub:getComputedStyle(document.querySelector('.card-sub')).fontSize,
              nav:getComputedStyle(document.querySelector('.nav-item')).fontSize
            })""")
            assert visual['sidebar']=='rgb(37, 45, 49)', visual
            assert visual['brand']=='rgb(207, 170, 67)', visual
            assert float(visual['cardSub'].replace('px',''))>=13, visual
            assert float(visual['nav'].replace('px',''))>=12, visual
            # Отображаемое имя и роль не должны дублироваться в боковой панели;
            # роль один раз явно показывается на странице профиля.
            assert page.locator('.sidebar-user-meta').inner_text().strip()=='Администратор'
            # Подписи формы создания проекта могут переноситься, но оба поля ввода должны иметь общую верхнюю линию.
            page.locator('.sidebar-nav [data-view="projects"]').click()
            page.locator('#project-name').wait_for()
            page.set_viewport_size({'width':1440,'height':900})
            project_fields=page.evaluate("""() => {
              const a=document.querySelector('#project-name'), b=document.querySelector('#project-product');
              const ra=a.getBoundingClientRect(), rb=b.getBoundingClientRect();
              return {nameTop:ra.top,productTop:rb.top};
            }""")
            assert abs(project_fields['nameTop']-project_fields['productTop'])<=1, project_fields
            page.evaluate("() => { document.documentElement.style.scrollBehavior='auto'; document.documentElement.scrollTop=0; document.body.scrollTop=0; window.scrollTo({top:0,left:0,behavior:'instant'}); }"); page.wait_for_timeout(120)
            page.screenshot(path=str(shots_dir/'06-projects-1440.png'),full_page=True)
            page.set_viewport_size({'width':390,'height':844})
            mobile_fields=page.evaluate("""() => {
              const a=document.querySelector('#project-name').getBoundingClientRect(), b=document.querySelector('#project-product').getBoundingClientRect();
              return {stacked:b.top>a.bottom};
            }""")
            assert mobile_fields['stacked'], mobile_fields
            page.locator('.sidebar-nav [data-view="profile"]').click()
            page.locator('.profile-details').wait_for()
            page.evaluate("() => { document.documentElement.style.scrollBehavior='auto'; document.documentElement.scrollTop=0; document.body.scrollTop=0; window.scrollTo({top:0,left:0,behavior:'instant'}); }"); page.wait_for_timeout(120)
            page.screenshot(path=str(shots_dir/'02-profile-1440.png'),full_page=True)
            assert page.locator('.profile-list').inner_text().count('Администратор')==1
            # Форматирование данных пользователя должно работать для всех пяти ролей, а не только для администратора bootstrap.
            role_checks=page.evaluate("""() => {
              const saved=state.user;
              const roles=[
                ['admin','Администратор'],['manager','Руководитель фабрики'],
                ['analyst','Аналитик'],['worker','Работник производства'],
                ['observer','Наблюдатель']
              ];
              const result=roles.map(([role,label])=>{
                state.user={role,full_name:'Тестовый пользователь',role_label:label};
                const distinct=userIdentity();
                state.user={role,full_name:label,role_label:label};
                const duplicate=userIdentity();
                return {role,showRoleForDistinct:distinct.showRole,rolePreserved:distinct.role===label,suppressDuplicate:!duplicate.showRole};
              });
              state.user=saved;return result;
            }""")
            assert len(role_checks)==5 and all(x['showRoleForDistinct'] and x['rolePreserved'] and x['suppressDuplicate'] for x in role_checks), role_checks
            # Проверяйте реальные маршруты на всех заданных контрольных ширинах, а не только на панели обзора.
            # Таблицы и карта процесса могут прокручиваться внутри своих блоков; весь документ не должен прокручиваться по горизонтали.
            admin_views=('projects','overview','map','floor','parameters','scenarios','lab','finance','diagnostics','assistant','users','audit','profile')
            for width in (1440,1280,1024,768,390):
                page.set_viewport_size({'width':width,'height':900})
                for view_id in admin_views:
                    nav=page.locator(f'.sidebar-nav [data-view="{view_id}"]')
                    assert nav.count()==1, f'Missing admin navigation route: {view_id}'
                    nav.click()
                    page.wait_for_timeout(35)
                    dims=page.evaluate("() => ({doc:document.documentElement.scrollWidth,body:document.body.scrollWidth,win:innerWidth,main:document.querySelector('.main')?.scrollWidth||0,mainClient:document.querySelector('.main')?.clientWidth||0})")
                    assert dims['doc']<=width+2 and dims['body']<=width+2, f'Horizontal document overflow at {width}px in {view_id}: {dims}'
                    assert dims['main']<=dims['mainClient']+2, f'Main content overflow at {width}px in {view_id}: {dims}'
                    if view_id=='assistant':
                        # Длинный заголовок истории, фрагмент кода и таблица Markdown должны оставаться внутри собственных контейнеров.
                        long_markdown = '# Аналитика\n\n| KPI | Значение |\n|---|---:|\n| Такт | 171 с |\n\n```python\n' + ('very_long_identifier_without_breaks_'.__str__() * 12) + '\n```'
                        page.evaluate("(content) => {if(state.assistantConversations[0]) state.assistantConversations[0].title='Очень длинное название диалога для проверки переноса строки без расширения рабочей области';state.assistantMessages=[{role:'assistant',content}];render();}", long_markdown)
                        page.wait_for_timeout(35)
                        assert page.locator('.assistant-table-wrap').count()==1
                        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth + 2'), f'Long assistant response overflow at {width}px'
            page.set_viewport_size({'width':390,'height':844})
            page.locator('[data-view="assistant"]').click()
            page.wait_for_timeout(100)
            page.evaluate("() => { document.documentElement.style.scrollBehavior='auto'; document.documentElement.scrollTop=0; document.body.scrollTop=0; window.scrollTo({top:0,left:0,behavior:'instant'}); }"); page.wait_for_timeout(120)
            page.screenshot(path=str(shots_dir/'05-anastasia-390.png'),full_page=True)
            page.set_viewport_size({'width':1440,'height':900})
            storage=page.evaluate("() => { try { return {available:true,value:localStorage.getItem('processlab_project')}; } catch (e) { return {available:false,error:e.name}; } }")
            if storage['available']:
                assert storage['value']=='venio-c', 'Selected project ID must be stored after a real login'
                page.reload();page.locator('.sidebar').wait_for(timeout=20000)
                assert page.evaluate("localStorage.getItem('processlab_project')")=='venio-c'
                assert page.evaluate('state.projectId')=='venio-c', 'Reload should restore the selected project from localStorage'
            else:
                print(f"NOTE: Browser origin denies localStorage ({storage['error']}); reload persistence is not verified in this sandbox.")
            # Интерфейс ассистента должен сообщать об отсутствии провайдера, а не имитировать ответ.
            page.locator('[data-view="assistant"]').click()
            page.locator('.assistant-card').wait_for(timeout=10000)
            page.evaluate("() => { document.documentElement.style.scrollBehavior='auto'; document.documentElement.scrollTop=0; document.body.scrollTop=0; window.scrollTo({top:0,left:0,behavior:'instant'}); }"); page.wait_for_timeout(120)
            page.screenshot(path=str(shots_dir/'03-anastasia-1440.png'),full_page=True)
            assert page.locator('.assistant-capabilities').count()==1
            assert not page.locator('.assistant-capabilities').evaluate('(e)=>e.open')
            assert 'Ollama не запущена' in page.locator('.qwen-status').inner_text()
            page.locator('#assistant-message').fill('Проанализируй текущее состояние производства')
            page.locator('#assistant-message-form button[type=submit]').click()
            page.locator('.assistant-error').wait_for(timeout=10000)
            assert 'локальной Ollama' in page.locator('.assistant-error').inner_text()
            assert ('POST','assistant',503) in api_replies
            page.locator('[data-view="map"]').click()
            page.locator('#flow-space svg').wait_for()
            page.evaluate("() => { document.documentElement.style.scrollBehavior='auto'; document.documentElement.scrollTop=0; document.body.scrollTop=0; window.scrollTo({top:0,left:0,behavior:'instant'}); }"); page.wait_for_timeout(120)
            page.screenshot(path=str(shots_dir/'04-process-map-1440.png'),full_page=False)
            assert page.locator('#flow-space [data-node]').count()==12
            assert page.locator('.map-tools').count()==1
            page.locator('[data-action="goto-target"]').first.click()
            # Перемещайте только визуальное положение; запуск симуляции не требуется.
            page.locator('#flow-space').evaluate('(e)=>e.scrollLeft=0')
            g=page.locator('#flow-space [data-node="o1"]')
            g.scroll_into_view_if_needed()
            rect=g.bounding_box()
            assert rect, 'drag target not visible'
            src=(rect['x']+rect['width']/2,rect['y']+rect['height']/2)
            before=page.evaluate('JSON.stringify(state.model.edges)')
            page.mouse.move(*src);page.mouse.down();page.mouse.move(src[0]+70,src[1]+35,steps=8);page.mouse.up()
            layout=page.evaluate('state.model.kpsc_layout?.o1')
            assert layout and layout['x']>0, f'Drag did not save: {layout}'
            assert before==page.evaluate('JSON.stringify(state.model.edges)'),'drag changed graph topology'
            page.locator('[data-action="reset-layout"]').click()
            page.wait_for_function('state.model.kpsc_layout===undefined',timeout=10000)
            assert page.evaluate('state.model.kpsc_layout===undefined')
            # AS-IS — базовое состояние только для чтения; редактирование выполняется в сценарии TO-BE.
            assert page.evaluate('state.showStage==="target"'), 'Resetting the visual layout must keep the editable target stage active'
            # Регрессионная проверка: ранее перетаскивание ошибочно блокировалось, если не было выбрано AS-IS.
            target_group=page.locator('#flow-space [data-node="o8"]')
            target_group.scroll_into_view_if_needed()
            target_box=target_group.bounding_box()
            assert target_box, 'TO-BE node not rendered'
            tx,ty=target_box['x']+target_box['width']/2,target_box['y']+target_box['height']/2
            before_edges=page.evaluate('JSON.stringify(state.model.edges)')
            page.mouse.move(tx,ty);page.mouse.down();page.mouse.move(tx+54,ty+25,steps=8);page.mouse.up()
            moved_pos=page.evaluate('state.model.kpsc_layout?.o8')
            assert moved_pos and moved_pos['x']>0, 'TO-BE drag was blocked'
            assert before_edges==page.evaluate('JSON.stringify(state.model.edges)'), 'TO-BE drag modified topology'
            # Перемещение с клавиатуры должно работать в обоих состояниях.
            page.locator('#flow-space [data-node="o8"]').focus()
            page.keyboard.press('ArrowRight')
            assert page.evaluate('state.model.kpsc_layout?.o8?.x')==moved_pos['x']+12
            page.locator('#flow-space [data-node="o8"]').click()
            inp=page.locator('[data-node-field="cycle_s"][data-node-id="o8"]')
            inp.fill('125');inp.press('Tab')
            page.wait_for_function("state.model.nodes.find(n=>n.id==='o8').cycle_s===125 && state.result.potential_bottleneck.cycle_s===125",timeout=10000)
            assert ('POST','simulate',200) in api_replies
            assert ('POST','validate',200) in api_replies
            # Сегментированный переключатель состояния: current / ideal / target сохраняет исходную логику состояний.
            page.locator('#stage-select [data-state-choice="ideal"]').click()
            page.wait_for_function("state.showStage==='ideal'")
            assert 'не рассчитано' in page.locator('.main').inner_text().lower()
            page.locator('#stage-select [data-state-choice="current"]').click()
            page.wait_for_function("state.showStage==='current'")
            # Исходная карточка AS-IS не должна изменяться после редактирования TO-BE.
            assert page.evaluate("state.baseline.nodes.find(n=>n.id==='o8').cycle_s")==171
            assert '171 с' in page.locator('#flow-space [data-node="o8"]').text_content()
            page.locator('#stage-select [data-state-choice="target"]').click()
            page.wait_for_function("state.showStage==='target'")
            assert '125 с' in page.locator('#flow-space [data-node="o8"]').text_content()
            # Отклоняйте недопустимую модель на сервере; интерфейс не должен её сохранять.
            page.locator('[data-node-field="workers"][data-node-id="o8"]').fill('0')
            page.locator('[data-node-field="workers"][data-node-id="o8"]').press('Tab')
            assert page.evaluate("state.model.nodes.find(n=>n.id==='o8').workers") == 1
            page.locator('[data-view="scenarios"]').click()
            page.locator('[data-action="compare"]').click()
            page.wait_for_function('state.comparison!==null',timeout=10000)
            assert ('POST','compare',200) in api_replies
            page.locator('[data-view="lab"]').click()
            page.locator('[data-action="analyze-all"]').click()
            page.wait_for_function("state.multiScenario && Object.keys(state.multiScenario.scenarios).length>=4",timeout=10000)
            assert ('POST','scenarios',200) in api_replies
            page.locator('#sensitivity-start').fill('50');page.locator('#sensitivity-end').fill('171')
            page.locator('[data-action="run-sensitivity"]').click()
            page.wait_for_function('state.sensitivity && state.sensitivity.points.length===5',timeout=10000)
            assert page.evaluate('state.sensitivity.bottleneck_migrations.length>0'), 'A parameter sweep should report a bottleneck move when its range crosses the competing cycle'
            page.locator('[data-action="scenario-report"]').click()
            page.locator('#scenario-report-frame').wait_for()
            assert 'Ограничения' in page.locator('#scenario-report-frame').get_attribute('srcdoc')
            assert page.locator('#dialog').inner_text().find('Сохранить в PDF')>=0
            assert ('POST','scenario-report',200) in api_replies
            page.locator('#dialog [data-action="close-dialog"]').click()
            # Сравнение должно обновить оба результата, после чего переключатель панели обзора должен показать соответствующую пару модели и результата.
            page.locator('[data-view="overview"]').click()
            assert page.locator('#dashboard-stage [data-state-choice="target"]').get_attribute('aria-pressed')=='true'
            def presented_card_value():
                return page.locator('.grid.metrics .metric').filter(has_text='Передано заказчику по модели').locator('.number').inner_text()
            assert presented_card_value()==f"{page.evaluate('state.result.presented')} шт."
            page.locator('#dashboard-stage [data-state-choice="current"]').click()
            assert page.evaluate('state.dashboardStage')=='current'
            assert presented_card_value()==f"{page.evaluate('state.baselineResult.presented')} шт."
            page.locator('#dashboard-stage [data-state-choice="target"]').click()
            assert page.evaluate('state.dashboardStage')=='target'
            assert presented_card_value()==f"{page.evaluate('state.result.presented')} шт."
            assert 'не рассчитывается' in page.locator('.actual-entry').inner_text()
            page.locator('#actual-presented-units').fill('0')
            page.locator('#actual-presented-units').press('Tab')
            page.wait_for_function('state.tools.actuals.presented_units===0')
            page.locator('#actual-accepted-units').fill('0')
            page.locator('#actual-accepted-units').press('Tab')
            page.wait_for_function('state.tools.actuals.accepted_units===0')
            assert 'не рассчитывается' in page.locator('.actual-entry').inner_text(), 'Процент не должен рассчитываться при нулевом знаменателе'
            page.locator('#actual-presented-units').fill('2')
            page.locator('#actual-presented-units').press('Tab')
            page.locator('#actual-accepted-units').fill('1')
            page.locator('#actual-accepted-units').press('Tab')
            page.locator('#actual-rejected-units').fill('1')
            page.locator('#actual-rejected-units').press('Tab')
            assert page.evaluate('state.tools.actuals')=={'presented_units':2,'accepted_units':1,'rejected_units':1}
            assert '50%' in page.locator('.actual-entry').inner_text()
            # Две гипотезы VENIO-C должны оставаться независимыми при переключении между ними.
            page.locator('[data-view="scenarios"]').click()
            page.locator('#scenario-choice').select_option('operation8_120')
            page.wait_for_function("state.activeScenario==='operation8_120' && state.comparison!==null",timeout=10000)
            assert page.evaluate("state.model.settings.transport_batch")==2
            assert page.evaluate("state.model.nodes.find(n=>n.id==='o8').cycle_s")==120
            assert page.evaluate("state.baseline.settings.transport_batch")==2
            assert page.evaluate("state.baseline.nodes.find(n=>n.id==='o8').cycle_s")==171
            page.locator('#scenario-choice').select_option('batch_one')
            page.wait_for_function("state.activeScenario==='batch_one' && state.comparison!==null",timeout=10000)
            assert page.evaluate("state.model.settings.transport_batch")==1
            assert page.evaluate("state.model.nodes.find(n=>n.id==='o8').cycle_s")==171
            # Сброс восстанавливает только редактируемое целевое состояние. AS-IS остаётся исходной базой сравнения.
            page.locator('[data-action="reset"]').click()
            page.wait_for_function("state.activeScenario==='custom' && state.comparison!==null",timeout=10000)
            assert page.evaluate("state.model.settings.transport_batch")==2
            assert page.evaluate("state.baseline.settings.transport_batch")==2
            page.wait_for_function('state.running===false && state.savingTarget===false && !state.savingPromise',timeout=10000)
            page.locator('[data-action="save-target"]').last.click()
            page.wait_for_function("state.savingTarget===false && state.saveStatus==='saved'",timeout=10000)

            # Регрессионная проверка исключения при отображении диагностики и стабильности автосохранения/навигации.
            page.locator('[data-view="diagnostics"]').click()
            page.locator('[data-why-step="0"]').wait_for()
            page.locator('[data-action="refresh-analysis"]').click()
            page.wait_for_function("state.analysis && state.analysis.findings.length>0",timeout=10000)
            assert 'Основание:' in page.locator('.data-card').first.inner_text()
            assert ('POST','analysis',200) in api_replies
            # Переход от рекомендации к H-02 должен сохранять независимый параметр H-01.
            recommendation=page.locator('[data-action="apply-recommendation"]').first
            if recommendation.count():
                custom_cycle=page.evaluate("state.scenarioCatalog.scenarios.custom.nodes.find(n=>n.id==='o8').cycle_s")
                recommendation.click()
                page.wait_for_function("state.view==='scenarios' && state.activeScenario==='operation8_120'",timeout=10000)
                assert page.evaluate("state.model.settings.transport_batch") == 2
                assert page.evaluate("state.model.nodes.find(n=>n.id==='o8').cycle_s") == 120
                page.locator('#scenario-choice').select_option('custom')
                page.wait_for_function("state.activeScenario==='custom' && state.comparison!==null",timeout=10000)
                assert page.evaluate("state.model.nodes.find(n=>n.id==='o8').cycle_s") == custom_cycle
                page.locator('[data-view="diagnostics"]').click()
            assert page.locator('[data-why-step]').count()==5
            assert page.locator('.d8-step').count()==8
            for i in range(5):
                field=page.locator(f'[data-why-step="{i}"]')
                assert not field.is_disabled(), f'Why step {i+1} should be available'
                field.fill(f'Ответ на шаг {i+1}')
            page.locator('[data-tool="problem.description"]').fill('Проверка сохранения диагноза')
            page.locator('[data-tool="d8.d1"]').fill('Состав группы назначен')
            before_causes=page.locator('[data-fishbone-category="люди"][data-fishbone-field="text"]').count()
            page.locator('[data-action="add-fishbone-cause"][data-category="люди"]').click()
            assert page.locator('[data-fishbone-category="люди"][data-fishbone-field="text"]').count()==before_causes+1
            page.locator('[data-fishbone-delete="люди"]').last.click()
            assert page.locator('[data-fishbone-category="люди"][data-fishbone-field="text"]').count()==before_causes
            page.locator('[data-view="overview"]').click()
            page.locator('[data-view="diagnostics"]').click()
            assert page.locator('[data-why-step="4"]').input_value()=='Ответ на шаг 5'
            assert page.locator('[data-tool="problem.description"]').input_value()=='Проверка сохранения диагноза'
            assert page.locator('[data-tool="d8.d1"]').input_value()=='Состав группы назначен'
            page.wait_for_timeout(700)
            stored=page.evaluate("api('workspace?project_id='+state.projectId)")
            assert stored['tools']['why'][4]=='Ответ на шаг 5'
            assert stored['tools']['problem']['description']=='Проверка сохранения диагноза'
            assert stored['tools']['d8']['d1']=='Состав группы назначен'
            assert stored['tools']['fishbone']['люди']==[]

            # Демо-режим не должен перезаписывать текущий целевой сценарий пользователя.
            page.locator('[data-view="overview"]').click()
            original_model=page.evaluate('JSON.stringify(state.model)')
            page.locator('[data-action="demo-start"]').click()
            page.wait_for_function('state.demoMode===true',timeout=10000)
            assert page.locator('.demo-guide').is_visible()
            assert page.locator('[data-action="save-target"]').is_disabled()
            for step in range(1,5):
                page.locator('[data-action="demo-next"]').click()
                page.wait_for_function(f'state.demoStep==={step}',timeout=10000)
            assert page.evaluate('state.demoMode && state.activeScenario!=="custom"')
            persisted_demo=page.evaluate("async()=>JSON.stringify((await api('workspace?project_id='+state.projectId)).model)")
            assert persisted_demo==original_model, 'Temporary demo scenario overwrote the persisted working model'
            page.locator('[data-action="demo-exit"]').first.click()
            page.wait_for_function('state.demoMode===false',timeout=10000)
            assert page.evaluate('JSON.stringify(state.model)')==original_model, "Exiting demo must restore the user model"

            # Проверьте панель администратора и полный цикл изолированного предпросмотра роли.
            page.locator('[data-view="users"]').click()
            page.locator('#create-user-form').wait_for()
            page.locator('#demo-profile-role').select_option('observer')
            page.locator('[data-action="demo-preview-start"]').click()
            page.locator('.demo-profile-banner').wait_for(timeout=20000)
            assert 'Наблюдатель' in page.locator('.demo-profile-banner').inner_text()
            assert page.locator('[data-view="users"]').count()==0, 'Preview must not expose administrator navigation'
            page.locator('[data-action="demo-preview-stop"]').click()
            page.locator('[data-view="users"]').wait_for(timeout=20000)
            page.locator('#demo-profile-role').select_option('worker')
            page.locator('[data-action="demo-preview-start"]').click()
            page.locator('#worker-demo-exit').wait_for(timeout=20000)
            assert 'Работник производства' in page.locator('.worker-card').inner_text()
            page.locator('#worker-demo-exit').click()
            page.locator('[data-view="users"]').wait_for(timeout=20000)
            assert page.evaluate('state.user.role')=='admin', 'Demo role preview must restore actual administrator session'
            # Выполняйте адаптивную проверку второй модели отдельно от сценария отладки VENIO-C.
            page.locator('[data-view="projects"]').click()
            page.locator('[data-action="create-project"]').wait_for()
            page.locator('#project-name').fill('Браузерная проверка')
            page.locator('#project-product').fill('Тестовое изделие')
            page.locator('[data-action="create-project"]').click()
            page.wait_for_function("state.model.status==='synthetic_demo'",timeout=10000)
            page.locator('[data-view="floor"]').click()
            assert 'пока не загружен' in page.locator('main').inner_text().lower()
            page.locator('[data-view="overview"]').click()
            mobile=browser.new_page(viewport={'width':390,'height':844},device_scale_factor=1,is_mobile=True,has_touch=True)
            mobile.set_default_timeout(10000)
            mobile.on('pageerror',lambda e: errors.append('mobile:'+str(e)))
            install_page(mobile)
            mobile.locator('#username').fill('admin'); mobile.locator('#password').fill('AdminPass2026Secure!'); mobile.locator('#login-form button[type=submit]').click()
            mobile.locator('.sidebar').wait_for(timeout=20000)
            mobile_visual=mobile.evaluate("""() => ({sidebar:getComputedStyle(document.querySelector('.sidebar')).backgroundColor,brand:getComputedStyle(document.querySelector('.brand-mark')).backgroundColor,navOverflow:getComputedStyle(document.querySelector('.sidebar-nav')).overflowX})""")
            assert mobile_visual['sidebar']=='rgb(37, 45, 49)' and mobile_visual['brand']=='rgb(207, 170, 67)', mobile_visual
            assert mobile_visual['navOverflow'] in ('auto','scroll'), mobile_visual
            mobile.locator('[data-view="map"]').click()
            if mobile.locator('[data-action="goto-target"]').count():
                mobile.locator('[data-action="goto-target"]').first.click()
            assert mobile.evaluate('state.showStage==="target"')
            assert mobile.locator('#flow-space svg').count()==1
            # Проверьте карту на узком экране, не считая искусственно сгенерированное нажатие
            # доказательством поддержки касаний и перетаскивания на реальном устройстве.
            assert mobile.locator('#flow-space [data-node]').count()==12
            assert mobile.locator('#flow-space').is_visible()
            assert mobile.evaluate('document.documentElement.scrollWidth <= window.innerWidth + 2'), 'Mobile layout causes horizontal page overflow'
            mobile.locator('#flow-space [data-node="o2"]').scroll_into_view_if_needed()
            mobile.screenshot(path=str(Path(tempfile.gettempdir())/'processlab-map-mobile.png'),full_page=True)
            assert not errors,errors
            assert not failed,failed
            assert not any(status>=500 and not (method=='POST' and endpoint=='assistant' and status==503) for method,endpoint,status in api_replies),api_replies
            print(json.dumps({'browser':'Chromium','result':'PASS','desktop_drag':True,'to_be_drag':True,'keyboard_layout':True,'backend_roundtrip':True,'compare':True,'diagnostics':True,'dashboard_sync':True,'isolated_scenarios':True,'generic':True,'demo_isolation':True,'mobile_layout':True,'mobile':True,'api_calls':api_replies,'errors':errors},ensure_ascii=False,indent=2))
            mobile.close();browser.close()
    finally:
        stop_server(proc)

def run_api_smoke():
    """Проверяет, что HTML, JS и CSS доступны, а интерфейс взаимодействует с работающим API backend.

    Это интеграционная HTTP smoke-проверка, а НЕ проверка перетаскивания элементов.
    Playwright, сторонние пакеты и системный браузер для неё не требуются.
    """
    import http.cookiejar
    import urllib.error

    proc, base_url = serve()
    cookies = http.cookiejar.CookieJar()
    client = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cookies))

    def get(path):
        with client.open(base_url + path.lstrip('/'), timeout=8) as response:
            return response.read().decode('utf-8'), response.status

    csrf_token=None
    def request(path, body):
        nonlocal csrf_token
        payload = json.dumps(body, ensure_ascii=False).encode('utf-8')
        headers={'Content-Type':'application/json'}
        if path!='login' and csrf_token: headers['X-CSRF-Token']=csrf_token
        req = urllib.request.Request(
            base_url + 'api/v1/' + path,
            data=payload,
            headers=headers,
            method='POST',
        )
        with client.open(req, timeout=8) as response:
            result=json.load(response)
            if result.get('csrf_token'): csrf_token=result['csrf_token']
            return result, response.status

    try:
        html, status = get('/')
        assert status == 200 and '/app.js' in html and '/styles.css' in html, 'HTML не подключает JS и CSS'
        js, status = get('/app.js')
        assert status == 200 and "async function api(" in js and "fetch('/api/v1/'" in js, 'JS не подключает API'
        css, status = get('/styles.css')
        assert status == 200 and len(css) > 500, 'CSS не загружается'
        unauth, status = get('api/v1/session')
        assert json.loads(unauth)['authenticated'] is False, 'Некорректный стартовый сеанс'
        login, status = request('login', {'username':'admin','password':'AdminPass2026Secure!'})
        assert status == 200 and login['authenticated'], 'Не удалось войти'
        auth, status = get('api/v1/session')
        assert json.loads(auth)['authenticated'], 'Cookie сессии не работает'
        demo, status = get('api/v1/demo')
        model = json.loads(demo)
        assert status == 200 and len(model['nodes']) >= 10, 'Сервер не отдал модель'
        validated, status = request('validate', model)
        assert status == 200 and validated['valid'], 'Валидация не работает'
        simulated, status = request('simulate', model)
        assert status == 200 and isinstance(simulated['presented'], int) and 'accepted' not in simulated and 'rejected' not in simulated, 'Движок моделирования не отделяет модельную передачу от фактической приёмки'
        comparison, status = request('compare', {'baseline':model,'scenario':model})
        assert status == 200 and isinstance(comparison, dict), 'Сравнение сценариев не работает'
        generic, status = get('api/v1/generic')
        assert status == 200 and isinstance(json.loads(generic)['nodes'], list), 'Пример другой фабрики недоступен'
        print('PASS: HTML + JS + CSS + login + session + модель + validate + simulate + compare + импорт другого процесса')
        print('Frontend ↔ backend: HTTP-интеграция работает. Проверку перетаскивания выполняй в браузере либо с --browser.')
    finally:
        stop_server(proc)


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(description='PROCESS LAB: проверка соединения frontend/backend')
    parser.add_argument('--browser', action='store_true', help='Дополнительная проверка интерфейса в Chromium через Playwright')
    options = parser.parse_args()
    try:
        if options.browser:
            run_browser()
        else:
            run_api_smoke()
    except Exception as exc:
        print(f'FAIL: {exc}', file=sys.stderr)
        sys.exit(1)

