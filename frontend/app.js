'use strict';
const $=sel=>document.querySelector(sel);
function readRememberedProject(){try{return window.localStorage.getItem('processlab_project');}catch(_){return null;}}
function rememberProject(id){try{window.localStorage.setItem('processlab_project',id);return true;}catch(_){return false;}}
const clone=v=>JSON.parse(JSON.stringify(v));
const esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const num=(n,d=0)=>n===null||n===undefined?'—':Number(n).toLocaleString('ru-RU',{maximumFractionDigits:d});
const countLabel=(value,forms)=>{const n=Math.abs(Number(value))%100,n1=n%10;const form=n>10&&n<20?forms[2]:n1===1?forms[0]:n1>=2&&n1<=4?forms[1]:forms[2];return `${value} ${form}`;};
const isVenio=m=>m?.id==='venio-c'&&m?.status==='illustrative_normative_scenario';
const short=n=>{if(n===null||n===undefined)return '—';return n>=60?`${num(n/60,1)} мин`:`${num(n,0)} с`;};
const TABS=[['projects','▣','Проекты'],['overview','▦','Обзор и KPI'],['map','↣','Карты КПСЦ'],['floor','▤','Планировка'],['parameters','≡','Параметры модели'],['scenarios','◫','Сравнение моделей'],['lab','⌁','Лаборатория сценариев'],['finance','₽','Экономика'],['diagnostics','✳','Разбор проблем'],['assistant','✦','Анастасия ИИ'],['users','♙','Пользователи'],['audit','▤','Журнал действий'],['profile','◉','Мой профиль']];
const state={user:null,csrfToken:null,workerData:null,adminUsers:[],adminAreas:[],auditEntries:[],model:null,initial:null,baseline:null,result:null,comparison:null,scenarioCatalog:null,activeScenario:'custom',view:'overview',selected:'o8',selectedEdgeIndex:null,pendingEdgeFrom:null,mapMode:'move',undoStack:[],redoStack:[],baselineResult:null,loading:false,dirty:false,showStage:'current',dashboardStage:'current',running:false,savingTarget:false,savingPromise:null,saveQueued:false,saveStatus:'saved',toolsDirty:false,tools:{why:['','','','',''],fishbone:{люди:'',метод:'',материалы:'',оборудование:'',измерения:'',среда:''},d8:{},actuals:{presented_units:null,accepted_units:null,rejected_units:null}},assistantAnswer:'',assistantRecognized:null,assistantContextLabel:'',assistantStatus:null,assistantConversations:[],assistantMessages:[],assistantConversationId:null,assistantConversationProjectId:null,assistantBusy:false,assistantError:'',assistantLastQuestion:'',assistantLoadedProjectId:null,demoMode:false,demoStep:0,demoSnapshot:null,dbReady:false,projectId:'venio-c',projectName:'',projectProduct:'',projects:[],pendingImport:null,analysis:null,sensitivity:null,multiScenario:null};
const FISHBONE_CATEGORIES=['люди','метод','материалы','оборудование','измерения','среда'];
const DEMO_STEPS=[
 {title:'Исходная модель AS-IS',description:'Открываем неизменённый исходный базис и фиксируем его параметры и допущения.',view:'overview',stage:'current'},
 {title:'Основные KPI',description:'Смотрим план, модельные передачи, НЗП и производительность; отделяем расчёт от факта.',view:'overview',stage:'current'},
 {title:'Диагностика Анастасии',description:'Запускаем правила и разбираем конкретные основания, показатели и ограничения.',view:'diagnostics',stage:'current'},
 {title:'Рекомендации и проверка',description:'Сопоставляем обнаруженные признаки с рекомендациями, рисками и способом проверки.',view:'diagnostics',stage:'current'},
 {title:'Переход к гипотезе',description:'Открываем независимую гипотезу из рекомендации, не объединяя H-01 и H-02.',view:'scenarios',stage:'target'},
 {title:'Параметры целевого сценария',description:'Показываем, какие параметры изменены и какие исходные значения сохранены.',view:'parameters',stage:'target'},
 {title:'Пересчёт модели',description:'Повторно рассчитываем выбранный сценарий и сравниваем его с исходным AS-IS.',view:'scenarios',stage:'target'},
 {title:'Сравнение KPI',description:'Проверяем разницы показателей, изменённые параметры и возможное смещение ограничения.',view:'scenarios',stage:'target'},
 {title:'Обновлённая карта потока',description:'Переходим к карте целевого состояния и выбираем операцию для просмотра её показателей.',view:'map',stage:'target'},
 {title:'Итоговый отчёт',description:'Сводим сценарии, результаты и ограничения модели в отчёт.',view:'lab',stage:'target'}
];
function normalizeTools(value={}){
 const next=clone(value||{});next.why=Array.isArray(next.why)?Array.from({length:5},(_,i)=>String(next.why[i]||'')):['','','','',''];
 next.problem=next.problem&&typeof next.problem==='object'?next.problem:{description:'',operation_id:''};
 next.fishbone=next.fishbone&&typeof next.fishbone==='object'?next.fishbone:{};
 for(const category of FISHBONE_CATEGORIES){const items=next.fishbone[category];next.fishbone[category]=Array.isArray(items)?items.map(x=>typeof x==='string'?{text:x,status:'unverified',evidence:''}:{text:String(x.text||''),status:x.status==='verified'?'verified':'unverified',evidence:String(x.evidence||'')}):(items?[{text:String(items),status:'unverified',evidence:''}]:[]);}
 next.d8=next.d8&&typeof next.d8==='object'?next.d8:{};
 const oldActuals=next.actuals&&typeof next.actuals==='object'?next.actuals:{};
 next.actuals={...oldActuals,
  presented_units:oldActuals.presented_units??null,
  accepted_units:oldActuals.accepted_units??oldActuals.units??oldActuals.production_fact??null,
  rejected_units:oldActuals.rejected_units??null};
 delete next.actuals.units;delete next.actuals.production_fact;
 return next;
}
function makeScenarioCatalog(baseline,target,saved={}){
 if(saved?.scenarios&&typeof saved.scenarios==='object'){
  const scenarios={};for(const [id,model] of Object.entries(saved.scenarios))if(model&&typeof model==='object')scenarios[id]=clone(model);
  if(!scenarios.custom)scenarios.custom=clone(target);
  if(isVenio(baseline)){
   if(!scenarios.batch_one){scenarios.batch_one=clone(baseline);scenarios.batch_one.settings.transport_batch=1;}
   if(!scenarios.operation8_120){scenarios.operation8_120=clone(baseline);const node=scenarios.operation8_120.nodes.find(n=>n.id==='o8');if(node){node.cycle_s=120;node.cycle_basis='target_hypothesis_not_fact';}}
   if(!scenarios.combined){scenarios.combined=clone(baseline);scenarios.combined.settings.transport_batch=1;const node=scenarios.combined.nodes.find(n=>n.id==='o8');if(node){node.cycle_s=120;node.cycle_basis='target_hypothesis_not_fact';}}
  }
  const active=scenarios[saved.active]?saved.active:'custom';
  scenarios[active]=clone(target);
  return {active,scenarios};
 }
 const scenarios={custom:clone(target)};
 if(isVenio(baseline)){
  const batch=clone(baseline);batch.settings.transport_batch=1;
  const op8=clone(baseline),node=op8.nodes.find(n=>n.id==='o8');if(node){node.cycle_s=120;node.cycle_basis='target_hypothesis_not_fact';}
  scenarios.batch_one=batch;scenarios.operation8_120=op8;const combined=clone(baseline);combined.settings.transport_batch=1;const combined8=combined.nodes.find(n=>n.id==='o8');if(combined8){combined8.cycle_s=120;combined8.cycle_basis='target_hypothesis_not_fact';}scenarios.combined=combined;
  const candidate=clone(target);candidate.settings.transport_batch=baseline.settings.transport_batch;
  const active=JSON.stringify(candidate)===JSON.stringify(baseline)?'batch_one':'custom';
  if(active==='batch_one'){scenarios.batch_one=clone(target);scenarios.custom=clone(baseline);}
  return {active,scenarios};
 }
 return {active:'custom',scenarios};
}
function updateWorkingScenario(model){
 if(!state.scenarioCatalog)state.scenarioCatalog={active:'custom',scenarios:{custom:clone(model)}};
 if(state.activeScenario!=='custom')state.activeScenario='custom';
 state.scenarioCatalog.active=state.activeScenario;
 state.scenarioCatalog.scenarios.custom=clone(model);
}
function scenarioTitle(id){return id==='batch_one'?'H-01 · транспортная партия 2 → 1':id==='operation8_120'?'H-02 · цикл операции 8: 171 → 120 с':id==='combined'?'H-01 + H-02 · комбинированная гипотеза':'Пользовательский целевой сценарий';}
function syncBusyButtons(){document.querySelectorAll('[data-action]').forEach(button=>{const action=button.dataset.action;const locked=(state.running&&['run','compare','live-transition','save-target','preset-bottleneck','preset-batch-one','recalculate-target'].includes(action))||(state.savingTarget&&action==='save-target')||(state.savingPromise&&['save-current','save-target'].includes(action));if(locked){button.disabled=true;button.dataset.busyDisabled='true';}else if(button.dataset.busyDisabled==='true'){button.disabled=false;delete button.dataset.busyDisabled;}});}
async function selectScenario(id){
 if(state.running)return false;
 const model=state.scenarioCatalog?.scenarios?.[id];if(!model)throw new Error('Целевой сценарий не найден');
 state.running=true;syncBusyButtons();paintSaveStatus();state.activeScenario=id;state.scenarioCatalog.active=id;state.model=clone(model);state.selected=state.model.nodes.find(n=>n.kind==='operation')?.id||state.selected;state.showStage='target';state.dashboardStage='target';state.comparison=null;state.result=null;state.dirty=false;render();
 try{
  const comparison=await api('compare',{baseline:state.baseline,scenario:state.model});
  state.comparison=comparison;state.baselineResult=comparison.baseline;state.result=comparison.scenario;
  await refreshExpertAnalysis();
  const saved=state.demoMode?true:await saveWorkspace();toast(state.demoMode?`${scenarioTitle(id)} открыт временно для демонстрации`:(saved?`${scenarioTitle(id)} загружен и пересчитан`: `${scenarioTitle(id)} пересчитан; сохранение не выполнено`));return saved;
 }catch(err){toast(`Не удалось открыть сценарий: ${err.message}`);return false;}
 finally{state.running=false;syncBusyButtons();paintSaveStatus();render();}
}
function toolValue(path){const [group,key]=path.split('.');return state.tools[group]?.[key]??'';}
function assignToolInput(path,value){const [group,key]=path.split('.');if(group==='why')state.tools.why[Number(key)]=value;else if(group==='actuals')state.tools.actuals[key]=value;else{state.tools[group]||(state.tools[group]={});state.tools[group][key]=value;}}
function updateFishboneField(input,validateEvidence=false){const c=input.dataset.fishboneCategory,i=Number(input.dataset.fishboneIndex),field=input.dataset.fishboneField,item=state.tools.fishbone?.[c]?.[i];if(!item)return false;item[field]=input.value;if(validateEvidence&&field==='status'&&input.value==='verified'&&!item.evidence.trim()){item.status='unverified';input.value='unverified';toast('Добавьте комментарий или свидетельство перед подтверждением причины');return false;}return true;}
function saveStatusText(){return state.running?'Пересчёт сценария…':state.saveStatus==='saving'?'Сохранение…':state.saveStatus==='pending'?'Есть несохранённый ввод':state.saveStatus==='error'?'Ошибка сохранения':'Изменения сохранены в проект';}
function paintSaveStatus(){const el=$('#save-status');if(el){el.textContent=saveStatusText();el.classList.toggle('save-error',state.saveStatus==='error');el.classList.toggle('save-pending',state.saveStatus==='pending'||state.saveStatus==='saving');}}
function syncWhyPrompts(){for(let i=0;i<5;i++){const label=$(`[data-why-label="${i}"]`),input=$(`[data-why-step="${i}"]`);if(i===0)continue;const prev=(state.tools.why[i-1]||'').trim();if(label)label.textContent=`Шаг ${i+1} · Почему после ответа: «${prev||'Сначала заполните предыдущий шаг'}»?`;if(input)input.disabled=!prev;}}
let toastTimer;
function toast(msg){const el=$('#toast');el.textContent=msg;el.classList.add('open');clearTimeout(toastTimer);toastTimer=setTimeout(()=>el.classList.remove('open'),4000);}
async function api(endpoint,body){
 const options={credentials:'same-origin'};
 if(body!==undefined){options.method='POST';options.headers={'Content-Type':'application/json'};if(state.csrfToken)options.headers['X-CSRF-Token']=state.csrfToken;options.body=JSON.stringify(body);}
 const response=await fetch('/api/v1/'+endpoint,options);let data;
 try{data=await response.json();}catch{throw new Error('Ошибка ответа сервера');}
 if(!response.ok)throw new Error(data.message||'Не удалось выполнить запрос');
 if(data.csrf_token)state.csrfToken=data.csrf_token;
 return data;
}
async function refreshExpertAnalysis(){
 const useCurrent=state.dashboardStage==='current';
 const model=useCurrent?state.baseline:state.model;
 state.analysis=await api('analysis',{model,baseline:state.baseline,scenarios:state.scenarioCatalog?.scenarios||{}});
 return state.analysis;
}
function btn(label,action,cls='',attrs=''){const editActions=['save-current','save-target','run','reset','recalculate-target','add-operation','add-edge','edit-selected-edge','delete-selected-edge','undo','redo','create-project','open-project','duplicate-project','delete-project','import','confirm-import-project','reset-layout','save-tools','add-fishbone-cause','link-finding','edit-target','preset-batch-one','preset-bottleneck','run-sensitivity'];const roleLock=editActions.includes(action)&&(!['admin','analyst'].includes(state.user?.role)||state.user?.demo_preview);const demoLock=state.demoMode&&['save-current','save-target','run','reset','recalculate-target','add-operation','add-edge','edit-selected-edge','delete-selected-edge','undo','redo','create-project','open-project','duplicate-project','delete-project','import','confirm-import-project','reset-layout','save-tools','add-fishbone-cause','link-finding'].includes(action);const busyLock=(state.running&&['run','compare','live-transition','save-target','preset-bottleneck','preset-batch-one','recalculate-target'].includes(action))||(state.savingTarget&&action==='save-target')||(state.savingPromise&&['save-current','save-target'].includes(action));const lock=demoLock||busyLock||roleLock;return `<button type="button" class="btn ${cls}" data-action="${action}" ${lock?'disabled':''} ${busyLock&&!demoLock?'data-busy-disabled="true"':''} ${attrs}>${label}</button>`;}
function label(status){return isVenio(state.model)?'Нормативы + гипотезы':status==='synthetic_demo'?'Синтетический пример':'Пользовательская модель · проверка источников';}
function statusBadge(){return `<span class="badge warning">◉ ${label(state.model.status)}</span>`;}
function provenanceLabel(node){
 if(node?.cycle_basis==='work_standard_not_observed')return 'Норматив, не фактический замер';
 if(node?.cycle_basis)return 'Значение расчётного сценария';
 if(node?.kind==='source'||node?.kind==='customer')return 'Подтверждённый элемент учебной модели';
 return 'Требует проверки';
}
function header(eyebrow,title,sub,actions=''){return `<div class="hero"><div><div class="eyebrow">${eyebrow}</div><h1>${esc(title)}</h1><p class="desc">${sub}</p></div><div class="hero-actions">${actions}</div></div>`;}
function disclaimer(){const synthetic=!isVenio(state.model);return `<div class="disclaimer"><span style="font-size:18px">⚠</span><div><strong>Граница достоверности</strong>${synthetic?'Это не верифицированная модель фабрики VENIO-C. Для пользовательского/синтетического процесса источник циклов, маршрутов и ресурсов необходимо проверять отдельно. Демонстрационные показатели не являются фактом производства.':'Рабочие нормативы базовой фабрики взяты из стандартов; это не фактические замеры смены. Связи подсборок требуют подтверждения экспертами. Результаты ниже — сценарный расчёт при явно заданных допущениях.'}</div></div>`;}
function panel(title,subtitle,content,right=''){return `<section class="card"><div class="section-row"><div><h2 class="card-title">${title}</h2><p class="card-sub">${subtitle}</p></div>${right}</div>${content}</section>`;}
function renderLogin(error=''){
 $('#app').innerHTML=`<div class="login-bg"><main class="login-card"><div class="brand-mark"><svg viewBox="0 0 24 24" fill="none" stroke="white" stroke-width="2.4"><path d="M3 18l6-7 4 4 8-10M15 5h6v6"/></svg></div><div class="eyebrow">ЦИФРОВОЙ ДВОЙНИК · ПРОЦЕССЫ</div><h1>ЦИФРОВАЯ ФАБРИКА</h1><p class="desc">Защищённый доступ к производственной аналитике, картам потока и сценарному моделированию.</p><form id="login-form"><div class="field"><label for="username">Логин или электронная почта</label><input id="username" name="username" type="text" required autocomplete="username" placeholder="Введите логин или почту"></div><div class="field"><label for="password">Пароль</label><div class="password-wrap"><input id="password" name="password" type="password" required autocomplete="current-password" placeholder="Введите пароль"><button type="button" class="password-toggle" id="toggle-password" aria-label="Показать пароль">Показать</button></div></div>${error?`<p class="auth-error">${esc(error)}</p>`:''}<button class="btn primary" type="submit">Войти в систему →</button></form><button type="button" class="text-link" id="forgot-password">Забыли пароль?</button><div class="login-tip">Учётные записи создаёт администратор. Если вы забыли пароль, обратитесь к администратору системы. Автоматическая отправка писем пока не настроена.</div></main></div>`;
 $('#toggle-password').addEventListener('click',()=>{const input=$('#password'),show=input.type==='password';input.type=show?'text':'password';$('#toggle-password').textContent=show?'Скрыть':'Показать';});
 $('#forgot-password').addEventListener('click',()=>showModal('Восстановление доступа','<p class="desc">Почтовый сервис не подключён, поэтому автоматическая ссылка восстановления не отправляется. Обратитесь к администратору для сброса пароля.</p>'));
 $('#login-form').addEventListener('submit',async e=>{e.preventDefault();try{const result=await api('login',{username:$('#username').value.trim(),password:$('#password').value});state.user=result.user;state.csrfToken=result.csrf_token;await init();}catch(err){renderLogin(err.message);}});
}
async function init(){
 try{
 const auth=await api('session');if(!auth.authenticated){state.user=null;state.csrfToken=null;renderLogin();return;}
 state.user=auth.user;state.csrfToken=auth.csrf_token;
 if(state.user?.must_change_password){state.view='profile';renderPasswordChange(true);return;}
 if(state.user?.role==='worker'){state.workerData=await api('worker/area');await loadAssistantWorkspace(true);renderWorkerArea();return;}
 const catalog=await api('projects');state.projects=catalog.projects||[];
 const remembered=readRememberedProject();
 const projectId=state.projects.some(p=>p.id===remembered)?remembered:(state.projects.some(p=>p.id==='venio-c')?'venio-c':state.projects[0]?.id);
 if(!projectId)throw new Error('В каталоге нет производственных моделей');
 await loadProject(projectId,false);render();
 }catch(err){$('#app').innerHTML=`<div class="loading-screen">Не удалось открыть проект: ${esc(err.message)}<p>Для запуска: <code>python -m backend.server</code></p></div>`;}
}
function demoGuide(){
 const step=DEMO_STEPS[state.demoStep];
 return `<section class="demo-guide" aria-label="Пошаговая демонстрация"><div class="demo-progress"><span>ДЕМОНСТРАЦИЯ · ШАГ ${state.demoStep+1} ИЗ ${DEMO_STEPS.length}</span><div class="demo-track"><i style="width:${100*(state.demoStep+1)/DEMO_STEPS.length}%"></i></div></div><div class="demo-guide-body"><div><b>${esc(step.title)}</b><p>${esc(step.description)}</p><small>Демо-режим не меняет исходную модель и блокирует редактирование. Выбор целевого сценария временный и будет восстановлен при выходе.</small></div><div class="demo-actions">${btn('Назад','demo-prev','small soft',state.demoStep===0?'disabled':'')}${btn(state.demoStep===DEMO_STEPS.length-1?'Сформировать отчёт':'Следующий шаг','demo-next','small primary')}${btn('Завершить','demo-exit','small soft')}</div></div></section>`;
}
async function startDemo(){
 if(state.demoMode)return;
 if(!await saveWorkspace())throw new Error('Сначала сохраните проект: запуск демонстрации отменён.');
 state.demoSnapshot={model:clone(state.model),initial:clone(state.initial),baseline:clone(state.baseline),result:clone(state.result),comparison:clone(state.comparison),scenarioCatalog:clone(state.scenarioCatalog),activeScenario:state.activeScenario,view:state.view,showStage:state.showStage,dashboardStage:state.dashboardStage,selected:state.selected,analysis:clone(state.analysis),sensitivity:clone(state.sensitivity),multiScenario:clone(state.multiScenario),baselineResult:clone(state.baselineResult),assistantAnswer:state.assistantAnswer,assistantRecognized:state.assistantRecognized,assistantContextLabel:state.assistantContextLabel};
 state.demoMode=true;state.demoStep=0;state.view='overview';state.dashboardStage='current';state.showStage='current';state.analysis=null;render();
}
async function exitDemo(){
 const snap=state.demoSnapshot;if(!snap){state.demoMode=false;render();return;}
 Object.assign(state,{model:clone(snap.model),initial:clone(snap.initial),baseline:clone(snap.baseline),result:clone(snap.result),comparison:clone(snap.comparison),scenarioCatalog:clone(snap.scenarioCatalog),activeScenario:snap.activeScenario,view:snap.view,showStage:snap.showStage,dashboardStage:snap.dashboardStage,selected:snap.selected,analysis:clone(snap.analysis),sensitivity:clone(snap.sensitivity),multiScenario:clone(snap.multiScenario),baselineResult:clone(snap.baselineResult),assistantAnswer:snap.assistantAnswer,assistantRecognized:snap.assistantRecognized,assistantContextLabel:snap.assistantContextLabel});
 state.demoMode=false;state.demoStep=0;state.demoSnapshot=null;
 const saved=await saveWorkspace();render();toast(saved?'Демонстрация завершена. Рабочее состояние проекта восстановлено.':'Рабочее состояние восстановлено в интерфейсе, но запись в базу не подтверждена. Проверьте статус сохранения.');
}
async function setDemoStep(next){
 if(!state.demoMode)return;
 const target=Math.max(0,Math.min(DEMO_STEPS.length-1,next));
 if(target<4&&state.demoStep>=4&&state.demoSnapshot){
  const original=state.demoSnapshot.activeScenario;
  if(state.scenarioCatalog?.scenarios?.[original])await selectScenario(original);
 }
 state.demoStep=target;const step=DEMO_STEPS[target];state.view=step.view;state.dashboardStage=step.stage;state.showStage=step.stage;
 if(target===2||target===3)await refreshExpertAnalysis();
 if(target===4){
  const choices=['operation8_120','batch_one','custom'];
  const pick=choices.find(id=>state.scenarioCatalog?.scenarios?.[id]);
  if(pick)await selectScenario(pick);
  else{state.view='scenarios';state.dashboardStage='target';state.showStage='target';}
 }
 if(target===6){
  state.result=await api('simulate',state.model);
  state.comparison=await api('compare',{baseline:state.baseline,scenario:state.model});
  state.baselineResult=state.comparison.baseline;state.result=state.comparison.scenario;
  await refreshExpertAnalysis();
 }
 if(target===9){
  const catalog=state.scenarioCatalog?.scenarios||{custom:state.model};
  state.multiScenario=await api('scenarios',{baseline:state.baseline,scenarios:catalog});
 }
 render();
}
function allowedTabs(){
 const role=state.user?.role;
 if(role==='admin')return TABS;
 if(role==='manager')return TABS.filter(([id])=>!['projects','parameters','users','audit'].includes(id));
 if(role==='analyst')return TABS.filter(([id])=>!['users','audit'].includes(id));
 if(role==='observer')return TABS.filter(([id])=>['overview','assistant','map','floor','scenarios','diagnostics','profile'].includes(id));
 return TABS.filter(([id])=>['profile','assistant'].includes(id));
}
function userIdentity(){
 const clean=value=>String(value||'').normalize('NFKC').trim().replace(/\s+/g,' ');
 const name=clean(state.user?.full_name||state.user?.username)||'Пользователь';
 const role=clean(state.user?.role_label)||'Пользователь';
 return {name,role,showRole:!!role&&name.toLocaleLowerCase('ru-RU')!==role.toLocaleLowerCase('ru-RU')};
}
function navGroup(title,ids,tabs){const items=ids.map(id=>tabs.find(tab=>tab[0]===id)).filter(Boolean);if(!items.length)return '';return `<div class="nav-caption">${title}</div>${items.map(([id,icon,label])=>`<button class="nav-item ${state.view===id?'active':''}" data-view="${id}" aria-current="${state.view===id?'page':'false'}" aria-label="${label}" title="${label}"><span class="miniicon" aria-hidden="true">${icon}</span><span class="nav-text">${label}</span></button>`).join('')}`;}
function shell(){
 const tabs=allowedTabs(),{name,role,showRole}=userIdentity();
 const isEditor=['admin','analyst'].includes(state.user?.role)&&!state.user?.demo_preview;
 const work=navGroup('Рабочая область',['projects','overview','map','floor','parameters','scenarios','lab','finance','diagnostics','assistant'],tabs);
 const management=navGroup('Администрирование',['users','audit'],tabs);
 const account=navGroup('Учётная запись',['profile'],tabs);
 const nav=work+management+account;
 const section=tabs.find(a=>a[0]===state.view)?.[2]||'Обзор';
 return `<aside class="sidebar"><div class="brand"><div class="brand-mark"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4"><path d="M3 18l6-7 4 4 8-10M15 5h6v6"/></svg></div><div class="brand-label"><b>ЦИФРОВАЯ ФАБРИКА</b><small>INDUSTRIAL PROCESS PLATFORM</small></div></div><nav class="sidebar-nav" aria-label="Разделы приложения">${nav}</nav><div class="nav-end"><button class="sidebar-user" data-view="profile" aria-label="Мой профиль"><span class="sidebar-user-avatar">${esc(name.slice(0,1).toUpperCase())}</span><span class="sidebar-user-meta"><b>${esc(name)}</b>${showRole?`<small>${esc(role)}</small>`:''}</span><span class="sidebar-user-chevron">›</span></button><button class="sidebar-logout" data-action="logout">↪ <span>Выйти</span></button></div></aside><div class="shell"><header class="topbar"><div class="breadcrumb"><span>${esc(state.projectName||'Рабочая область')}</span><span class="breadcrumb-separator">/</span><strong>${esc(section)}</strong></div><div class="topbar-actions"><span class="topbar-status ${state.saveStatus==='error'?'save-error':''}" id="save-status"><i class="status-dot"></i>${saveStatusText()}</span>${isEditor?btn('✓ <span class="hide-mobile">Сохранить</span>','save-current','small'):''}${isEditor?btn('◆ <span class="hide-mobile">Сохранить целевое</span>','save-target','small soft'):''}${isEditor?btn('▶ <span class="hide-mobile">Рассчитать</span>','run','small primary'):''}${isEditor?btn(state.demoMode?'Выйти из демо':'▶ Демо-режим',state.demoMode?'demo-exit':'demo-start','small soft'):''}</div></header>${state.user?.demo_preview?`<div class="demo-profile-banner">ДЕМО-ПРОФИЛЬ: ${esc(state.user.role_label)} · тестовые данные · запись и реальные административные действия отключены <button data-action="demo-preview-stop">Вернуться к администратору</button></div>`:''}${state.demoMode?demoGuide():''}<main class="main">${renderPage()}<p class="footer-note">Цифровая фабрика · Данные и права доступа проверяются сервером.</p></main></div>`;
}
function scrollAssistantToBottom(){const panel=$('#assistant-messages');if(panel)panel.scrollTop=panel.scrollHeight;}
function render(){if(state.user?.role==='worker'){renderWorkerArea();scrollAssistantToBottom();return;}if(!state.model)return;$('#app').innerHTML=shell();scrollAssistantToBottom();}
function renderWorkerArea(){
 const d=state.workerData||{area:state.user?.production_area,operations:[],message:'Нет данных участка'};
 $('#app').innerHTML=`<div class="login-bg worker-bg"><main class="worker-card worker-card-wide"><div class="brand-mark">▦</div><div class="eyebrow">РАБОЧЕЕ МЕСТО ПРОИЗВОДСТВА</div><h1>ЦИФРОВАЯ ФАБРИКА</h1><p class="desc">${esc(state.user?.full_name||'')}</p><div class="worker-meta"><b>Роль:</b> Работник производства<br><b>Назначенный участок:</b> ${esc(d.area||'Не назначен')}</div>${d.message?`<div class="note">${esc(d.message)}</div>`:''}<h2>Операции участка</h2>${d.operations?.length?d.operations.map(o=>`<article class="worker-operation"><b>${esc(o.name||o.id)}</b><span>Цикл: ${o.cycle_s??'—'} с</span><span>Рабочие места: ${o.workers??'—'}</span><small>${esc(o.evidence||'Технологическая информация не указана')}</small></article>`).join(''):'<p class="empty">Для назначенного участка пока нет операций с подтверждённой привязкой в модели.</p>'}${assistantChatPanel(false)}<button class="btn soft" id="worker-profile">Мой профиль / сменить пароль</button> ${state.user?.demo_preview?'<button class="btn primary" id="worker-demo-exit">Вернуться к администратору</button>':''} <button class="btn" id="worker-logout">Выйти</button></main></div>`;
 $('#worker-profile').onclick=()=>renderPasswordChange(false);$('#worker-demo-exit')?.addEventListener('click',async()=>{try{await api('demo-preview/stop',{});await init();}catch(e){toast(e.message);}});$('#worker-logout').onclick=async()=>{await api('logout',{});state.user=null;state.csrfToken=null;renderLogin();};
}
function usersView(){
 const rows=state.adminUsers.map(u=>`<tr><td>${esc(u.full_name)}</td><td>${esc(u.username)}</td><td>${esc(u.email||'—')}</td><td>${esc(u.role_label)}</td><td>${esc(u.production_area||'—')}</td><td>${u.is_active?'Активна':'Заблокирована'}</td><td>${esc(u.created_at)}</td><td>${esc(u.last_login_at||'—')}</td><td><button class="btn small soft" data-admin-edit="${u.id}">Изменить</button> <button class="btn small" data-admin-block="${u.id}" data-blocked="${u.is_active?1:0}">${u.is_active?'Заблокировать':'Разблокировать'}</button> <button class="btn small" data-admin-reset="${u.id}">Сбросить пароль</button></td></tr>`).join('');
 return `${header('АДМИНИСТРИРОВАНИЕ','Пользователи','Создание учётных записей, назначение ролей и участков. Роли меняются только администратором.')}<section class="card"><h2 class="card-title">Демонстрация ролевых интерфейсов</h2><p class="card-sub">Переключение создаёт отдельный серверный режим просмотра на синтетической модели. Реальные проекты и административные операции недоступны.</p><div class="tablo"><select id="demo-profile-role"><option value="manager">Руководитель</option><option value="analyst">Аналитик</option><option value="worker">Работник</option><option value="observer">Наблюдатель</option></select><button class="btn primary" data-action="demo-preview-start">Открыть демо-профиль</button></div></section><section class="card"><h2 class="card-title">Создать пользователя</h2><form id="create-user-form" class="form-grid"><div class="field"><label>ФИО</label><input name="full_name" required maxlength="160"></div><div class="field"><label>Логин</label><input name="username" required maxlength="80"></div><div class="field"><label>Электронная почта</label><input name="email" type="email"></div><div class="field"><label>Роль</label><select name="role"><option value="manager">Руководитель фабрики</option><option value="analyst">Аналитик</option><option value="worker">Работник производства</option><option value="observer">Наблюдатель</option><option value="admin">Администратор</option></select></div><div class="field"><label>Производственный участок</label><input name="production_area" list="production-areas" maxlength="120" placeholder="Введите реальное название участка"><datalist id="production-areas">${(state.adminAreas||[]).map(a=>`<option value="${esc(a)}">`).join('')}</datalist><small>Название вводит администратор по фактической структуре предприятия. В модели 5.0 участки пока не размечены — сотрудник увидит пустой список операций, пока операции не будут связаны с этим участком.</small></div><div class="field"><label>Временный пароль (12+ символов)</label><input name="temporary_password" type="password" minlength="12" required></div><button class="btn primary" type="submit">Создать учётную запись</button></form></section><section class="card"><h2 class="card-title">Список пользователей</h2><div class="table-scroll"><table><thead><tr><th>ФИО</th><th>Логин</th><th>Почта</th><th>Роль</th><th>Участок</th><th>Статус</th><th>Создан</th><th>Последний вход</th><th>Действия</th></tr></thead><tbody>${rows||'<tr><td colspan="9">Пользователей пока нет</td></tr>'}</tbody></table></div></section>`;
}
function auditView(){
 return `${header('БЕЗОПАСНОСТЬ','Журнал действий','Последние 500 событий. Пароли, токены и иные секреты в журнал не записываются.')}<section class="card"><div class="table-scroll"><table><thead><tr><th>Дата и время</th><th>Пользователь</th><th>Действие</th><th>Объект</th><th>Результат</th></tr></thead><tbody>${state.auditEntries.map(x=>`<tr><td>${esc(x.created_at)}</td><td>${esc(x.username||'Система')}</td><td>${esc(x.action)}</td><td>${esc([x.object_type,x.object_id].filter(Boolean).join(': ')||'—')}</td><td>${esc(x.result)}</td></tr>`).join('')}</tbody></table></div></section>`;
}
function renderPasswordChange(force){
 $('#app').innerHTML=`<div class="login-bg"><main class="login-card"><div class="eyebrow">УЧЁТНАЯ ЗАПИСЬ</div><h1>${force?'Требуется смена пароля':'Изменить пароль'}</h1><p class="desc">Используйте новый пароль длиной не менее 12 символов, содержащий буквы и цифры.</p><form id="password-change-form"><div class="field"><label>Старый пароль</label><input name="old_password" type="password" autocomplete="current-password" required></div><div class="field"><label>Новый пароль</label><input name="new_password" type="password" autocomplete="new-password" minlength="12" required></div><div class="field"><label>Подтверждение нового пароля</label><input name="confirm_password" type="password" autocomplete="new-password" minlength="12" required></div><button class="btn primary" type="submit">Сохранить новый пароль</button></form>${force?'':'<button class="text-link" id="back-profile">Вернуться в приложение</button>'}</main></div>`;
 $('#password-change-form').addEventListener('submit',async e=>{e.preventDefault();const f=new FormData(e.target);try{const r=await api('password/change',Object.fromEntries(f.entries()));state.user.must_change_password=false;toast(r.message);await init();}catch(err){toast(err.message);}});
 $('#back-profile')?.addEventListener('click',()=>{if(state.user?.role==='worker')renderWorkerArea();else{state.view='profile';render();}});
}
function profileView(){const {name,role,showRole}=userIdentity();return `${header('УЧЁТНАЯ ЗАПИСЬ','Мой профиль','Персональные данные, назначенная роль и безопасность доступа.')}<div class="profile-grid"><section class="card profile-summary"><div class="profile-avatar">${esc(name.slice(0,1).toUpperCase())}</div><div><h2>${esc(name)}</h2><p class="card-sub">${esc(state.user?.username||'')}</p></div></section><section class="card profile-details"><div class="section-row"><div><h2 class="card-title">Данные учётной записи</h2><p class="card-sub">Информация из текущей серверной сессии</p></div></div><dl class="profile-list"><div><dt>Логин</dt><dd>${esc(state.user?.username||'—')}</dd></div><div><dt>Роль</dt><dd>${esc(role)}</dd></div><div><dt>Электронная почта</dt><dd>${esc(state.user?.email||'Не указана')}</dd></div><div><dt>Производственный участок</dt><dd>${esc(state.user?.production_area||'Не назначен')}</dd></div></dl></section><section class="card profile-security"><div><h2 class="card-title">Безопасность</h2><p class="card-sub">Регулярно обновляйте пароль и не передавайте данные входа другим пользователям.</p></div><button class="btn primary" data-action="change-password">Изменить пароль</button></section></div>`;}
function renderPage(){switch(state.view){case 'assistant':return assistantView();case 'users':return usersView();case 'audit':return auditView();case 'profile':return profileView();case 'projects':return projectsView();case 'map':return mapView();case 'floor':return floorView();case 'parameters':return parameterView();case 'scenarios':return scenarioView();case 'lab':return labView();case 'finance':return financeView();case 'diagnostics':return ['manager','observer'].includes(state.user?.role)?readOnlyDiagnosticsView():diagnosticsView();default:return overviewView();}}
function projectsView(){
 const cards=state.projects.map(p=>`<article class="card"><div class="section-row"><div><h2 class="card-title">${esc(p.name)} ${p.id===state.projectId?'<span class="badge green">Открыт</span>':''}</h2><p class="card-sub">${esc(p.product||'Продукция не указана')}<br><span class="tiny">Идентификатор: ${esc(p.id)}</span></p></div></div><div class="tablo">${btn('Открыть','open-project','small primary',`data-project-id="${esc(p.id)}"`)}${btn('Дублировать','duplicate-project','small',`data-project-id="${esc(p.id)}"`)}${btn('Экспортировать','export-project','small',`data-project-id="${esc(p.id)}"`)}${btn('Удалить','delete-project','small danger',`data-project-id="${esc(p.id)}" ${p.id==='venio-c'?'disabled':''}`)}</div></article>`).join('');
 return `${header('КАТАЛОГ','Проекты и производства','Каждая модель хранится отдельно вместе с текущим и целевым состояниями, расчётами и записями разбора.',btn('Импортировать модель как новый проект','import','small'))}<div class="grid half"><section class="card"><h2 class="card-title">Создать производство</h2><p class="card-sub">Новая модель начнётся с нейтрального учебного маршрута. Замените данные подтверждёнными сведениями предприятия.</p><div class="form-grid project-create-fields" style="margin-top:16px"><div class="field"><label for="project-name">Название проекта</label><input id="project-name" maxlength="160" placeholder="Например, участок сборки"></div><div class="field"><label for="project-product">Выпускаемая продукция</label><input id="project-product" maxlength="160" placeholder="Название изделия"></div></div><div style="margin-top:13px">${btn('Создать проект','create-project','primary')}</div></section><section class="card"><h2 class="card-title">Сохранение и импорт</h2><p class="card-sub">Импорт проверяет модель версии 4 и сохраняет её отдельным проектом после предварительного просмотра. Существующий VENIO-C не перезаписывается.</p><div style="margin-top:16px">${btn('Выбрать файл модели','import','small')}</div><p class="tiny muted" style="margin-top:12px">Импорт из таблицы пока не включён: сначала нужен согласованный шаблон и проверка соответствия полей.</p></section></div><div style="height:16px"></div><div class="grid half">${cards||'<section class="card empty">Пока нет проектов</section>'}</div>`;
}
function metric(title,value,hint,cls='',percent=0){const keys={'Передано заказчику по модели':'presented','Завершено на ОТК':'finished','Не передано заказчику к концу смены':'not_transferred','Модельное время до передачи':'avg_flow_s','Модельное НЗП':'modelled_wip_units','Модельное внутреннее списание':'scrap_simulated','Потенциальное узкое место':'bottleneck_cycle_s'};const key=keys[String(title).replace(/<[^>]*>/g,'')];return `<button type="button" class="card metric ${cls}" ${key?`data-kpi="${key}" title="Открыть паспорт показателя"`:''}><div class="label">${title}${key?' ⓘ':''}</div><div class="number">${value}</div><div class="hint">${hint}</div><div class="mini-trend"><i style="width:${Math.max(1,Math.min(100,percent))}%"></i></div></button>`;}
function operationRows(result){
 if(!result)return `<div class="empty">Нужен расчёт</div>`;
 const max=Math.max(...result.operations.map(o=>o.cycle_s),1);
 return `<div class="bars">${result.operations.map(o=>`<div class="bar-row ${o.risk_above_takt?'hot':''}" title="${esc(o.name)}"><span class="title">${esc(o.name)}</span><span class="bar-track"><span style="width:${(o.cycle_s/max*100).toFixed(1)}%"></span></span><span class="value">${num(o.cycle_s)} с</span></div>`).join('')}</div>`;
}
function overviewView(){
 const stage=state.dashboardStage==='target'?'target':'current';
 const m=stage==='current'?state.baseline:state.model;
 const s=m.settings,r=stage==='current'?state.baselineResult:state.result,b=r?.potential_bottleneck,synthetic=!isVenio(m);
 const stageName=stage==='current'?'Текущее состояние':'Целевое состояние · расчётная гипотеза';
 const actualPlan=state.baseline.settings.target_units;
 const opCount=m.nodes.filter(n=>n.kind==='operation').length, qcCount=m.nodes.filter(n=>n.kind==='quality').length;
 const actions=`${btn('↣ Карта потока','goto-map','')}${btn('◫ Проверить гипотезу','goto-scenarios','primary')}`;
 const presented=r?.presented??null;
 const actuals=state.tools.actuals||{};
 const actualAcceptanceRate=actuals.presented_units>0&&actuals.accepted_units!==null&&actuals.accepted_units!==undefined
  ?`${num(100*actuals.accepted_units/actuals.presented_units,1)}%`:'не рассчитывается';
 const node8=m.nodes.find(n=>n.id==='o8');
 const bottleneckNote=synthetic?`<b>Что означает ${esc(b?.name||'ограничение')}</b><p>В синтетическом примере самая медленная операция — ${esc(b?.name||'не определена')} (${num(b?.cycle_s)} с/изд). Измените её параметры и сравните сценарии. Эти значения демонстрационные, а не измеренные.</p>`:`<b>Потенциальное ограничение в этом состоянии</b><p>Операция № 8: <b>${num(node8?.cycle_s)} с</b> при такте <b>${num(s.takt_s)} с</b>. ${node8?.cycle_basis==='work_standard_not_observed'?'171 с — норматив рабочего стандарта, а не замер смены.':'Время задано как параметр расчётной гипотезы; исходный норматив 171 с не меняется.'} Это риск по модели, а не подтверждённый простой на площадке.</p>`;
 const evidence=synthetic?`<div class="source-row"><div class="source-id">≈</div><div><b>Параметры учебной модели</b><p>Значения требуют проверки перед выводами о производстве.</p></div><span class="badge red">Сценарий</span></div><div class="source-row"><div class="source-id">?</div><div><b>Фактические измерения</b><p>Измерения для этого процесса не внесены.</p></div><span class="badge red">Нет данных</span></div>`:`<div class="source-row"><div class="source-id">✓</div><div><b>Времена операций</b><p>Нормативы отдельно от фактических замеров смены.</p></div><span class="badge green">Норматив</span></div><div class="source-row"><div class="source-id">?</div><div><b>Фактические замеры</b><p>Циклы, ожидания, НЗП и маршрут логиста не измерены.</p></div><span class="badge red">Нет данных</span></div><div class="source-row"><div class="source-id">≈</div><div><b>Технологические связи</b><p>Предварительная модель, ожидает подтверждения.</p></div><span class="badge red">Гипотеза</span></div>`;
 return `${header('ПРОИЗВОДСТВЕННАЯ АНАЛИТИКА',synthetic?'Универсальный конструктор потока':'Информационный центр',`<b>${esc(m.product||m.name)}</b>. ${stageName}. Прогноз относится к выбранному состоянию; факт вносится отдельно.`,actions)}
 ${disclaimer()}<div class="tablo">${statusBadge()}<span class="state-control-label">Состояние</span>${stateSelector('dashboard-stage',stage,'dashboard',[['current','Текущее'],['target','Целевое · гипотеза']])}<span class="badge grey">${opCount} операций + ${qcCount} ОТК</span><span class="badge grey">Смена ${num(s.shift_s/60)} мин</span><span class="badge grey">Такт ${num(s.takt_s)} секунд</span></div>
 <section class="grid metrics">${metric('План на смену',num(s.target_units),'Задание модели, шт.','primary-metric',100)}${metric('Запущено в модель',num(r?.released)+' шт.','Количество изделий, запущенных в расчётный поток','',r?.released?60:0)}${metric('Завершено на ОТК',num(r?.finished)+' шт.','Расчётное количество завершивших операцию ОТК','',r?.finished?60:0)}${metric('Передано заказчику по модели',num(presented)+' шт.','Модельная передача после ОТК; это не фактическая приёмка заказчиком','',presented?60:0)}${metric('Не передано заказчику к концу смены',num(r?.not_transferred)+' шт.','Незавершённые и списанные внутри модели изделия могут входить в это число; это не клиентские отказы','warn',r?.not_transferred?60:0)}${metric('Модельное время до передачи',short(r?.avg_flow_s),'Среднее модельное время от запуска до передачи заказчику','',r?.avg_flow_s?50:0)}${metric('Модельное НЗП',num(r?.modelled_wip_units)+' шт.',r?.wip_unit_definition||'Расчётное число комплектов в процессе','',r?.modelled_wip_units?50:0)}${metric('Модельное внутреннее списание',num(r?.scrap_simulated)+' шт.','Гипотеза событий списания внутри симулятора; не фактический брак','warn',r?.scrap_simulated?50:0)}${metric('Потенциальное узкое место',b?num(b.cycle_s)+' с':'—',b?esc(b.name):'Нужно рассчитать','warn',b?100*b.cycle_s/(s.takt_s*2):0)}</section>
 <div class="note actual-entry"><b>Фактические данные смены:</b> приёмка и отказы заказчика вводятся отдельно; симулятор их не рассчитывает.${actuals.accepted_units==null?'':' Фактически принято: '+num(actuals.accepted_units)+' шт.'} · <b>Отклонение фактической приёмки от плана текущего состояния:</b> ${actuals.accepted_units==null?'—':num(actuals.accepted_units-actualPlan)+' шт.'}<div class="form-grid" style="margin-top:10px"><div class="field"><label for="actual-presented-units">Фактически предъявлено заказчику, шт.</label><input id="actual-presented-units" type="number" min="0" max="10000" step="1" value="${actuals.presented_units??''}" data-tool="actuals.presented_units" placeholder="Нет данных"></div><div class="field"><label for="actual-accepted-units">Фактически принято заказчиком, шт.</label><input id="actual-accepted-units" type="number" min="0" max="10000" step="1" value="${actuals.accepted_units??''}" data-tool="actuals.accepted_units" placeholder="Нет данных"></div><div class="field"><label for="actual-rejected-units">Фактически отклонено заказчиком, шт.</label><input id="actual-rejected-units" type="number" min="0" max="10000" step="1" value="${actuals.rejected_units??''}" data-tool="actuals.rejected_units" placeholder="Нет данных"></div></div><p class="tiny">Доля фактически принятых от предъявленных: <b>${actualAcceptanceRate}</b>${actualAcceptanceRate==='не рассчитывается'?' — внесите количество предъявленных изделий больше нуля и фактически принятое количество.':' (принято / предъявлено).'} Отказы вводятся только по фактическим данным.</p></div>
 <div class="note" style="margin:12px 0 16px"><b>${stageName} — расчёт симулятора за ${num(s.shift_s/60,1)} мин, не факт производства.</b> План: ${num(s.target_units)} шт.; запущено: ${num(r?.released)} шт.; завершено на ОТК: ${num(r?.finished)} шт.; передано заказчику по модели: ${num(presented)} шт.; не передано заказчику к концу смены: ${num(r?.not_transferred)} шт. Непереданные изделия могут быть незавершёнными или списанными внутри модели; это не клиентские отказы. Фактическая приёмка и клиентские отказы не моделируются.</div>
 <div class="grid cols"><div>${panel('Баланс операций',synthetic?'Все времена синтетические, а не нормативные':'Время на изделие по стандартам; красным отмечено превышение такта',operationRows(r),btn('Все параметры','goto-parameters','small'))}<div class="callout"><div class="icon">!</div><div>${bottleneckNote}</div></div></div><div>${panel('Как устроен расчёт','От исходных данных до управленческого решения',`<ol class="list-clean">${['Изучить нормативы и фактические замеры','Зафиксировать материальный и информационный потоки','Заполнить недостающие параметры','Найти потенциальное ограничение','Сравнить текущее и целевое состояния как сценарии'].map((x,i)=>`<li><span class="pill-step">${i+1}</span>${x}</li>`).join('')}</ol>`)}<div style="height:16px"></div>${panel('Статус данных','Не скрываем неизвестные показатели',evidence)}</div></div>`;
}
function graphGeometry(model,layoutOverride=null){
 const by=Object.fromEntries(model.nodes.map(n=>[n.id,n]));const incoming={};const outgoing={};model.nodes.forEach(n=>{incoming[n.id]=[];outgoing[n.id]=[];});
 model.edges.forEach(e=>{if(by[e.from]&&by[e.to]){incoming[e.to].push(e.from);outgoing[e.from].push(e.to);}});
 const indegree=Object.fromEntries(model.nodes.map(n=>[n.id,incoming[n.id].length]));let ready=model.nodes.filter(n=>!indegree[n.id]).map(n=>n.id),layers={},order=[];
 let attempts=0;
 while(ready.length&&attempts++<200){const n=ready.shift();order.push(n);layers[n]=Math.max(0,...incoming[n].map(x=>(layers[x]||0)+1));for(const to of outgoing[n]){indegree[to]--;if(indegree[to]===0)ready.push(to);}}
 model.nodes.forEach(n=>{if(layers[n.id]===undefined)layers[n.id]=0;});
 const groups={};model.nodes.forEach(n=>{const k=layers[n.id];(groups[k]||(groups[k]=[])).push(n);});
 const countMax=Math.max(...Object.values(groups).map(a=>a.length));const H=Math.max(560,countMax*125+105);const W=(Math.max(...Object.keys(groups).map(Number),1)+1)*208+130;
 const positions={};Object.keys(groups).sort((a,b)=>a-b).forEach(key=>{const group=groups[key];group.sort((a,b)=>a.id.localeCompare(b.id));group.forEach((node,i)=>{positions[node.id]={x:35+key*208,y:105+(H-160)*(i+.5)/group.length-40};});});
 // Храните пространственную раскладку отдельно от технологических зависимостей.
 for(const [id,p] of Object.entries(layoutOverride||model.kpsc_layout||{})){
  if(positions[id]&&Number.isFinite(p.x)&&Number.isFinite(p.y))positions[id]={x:p.x,y:p.y};
 }
 const graphW=Math.max(W, ...Object.values(positions).map(p=>p.x+195));
 const graphH=Math.max(H, ...Object.values(positions).map(p=>p.y+120));
 return {by,positions,W:graphW,H:graphH,incoming};
}
function edgeVerification(edge){return edge.verification||(edge.category==='supply'||edge.category==='handoff'?'documented_control':'requires_expert_confirmation');}
function edgeStatusLabel(edge){const v=edgeVerification(edge);return v==='documented_control'||v==='confirmed'?'Подтверждена':v==='pending_expert_confirmation'?'Ожидает подтверждения':'Гипотеза';}
function graphSvg(model=state.model,result=null){
 result=result||(model===state.baseline?state.baselineResult:state.result);
 const g=graphGeometry(model),{positions}=g,s=model.settings;
 const opStats=Object.fromEntries((result?.operations||[]).map(o=>[o.id,o]));
 const bottleneckId=result?.potential_bottleneck?.id;
 const svgLines=model.edges.map((e,index)=>{let a=positions[e.from],b=positions[e.to];if(!a||!b)return '';
 const x=a.x+148,y=a.y+34,x2=b.x,y2=b.y+34;
 const supply=e.category==='supply';const status=edgeVerification(e);const assumed=status==='requires_expert_confirmation';const pending=status==='pending_expert_confirmation';
 const bend=Math.max(50,(x2-x)/2);const d=`M${x},${y} C${x+bend},${y} ${x2-bend},${y2} ${x2},${y2}`;
 const selected=model===state.model&&state.selectedEdgeIndex===index;
 return `<g class="material-edge ${selected?'selected':''}" data-edge-index="${index}" tabindex="0" role="button" aria-label="Материальная связь ${esc(e.from)} → ${esc(e.to)}. ${edgeStatusLabel(e)}"><path class="edge-hit" d="${d}" fill="none" stroke="transparent" stroke-width="18" pointer-events="stroke"/><path class="edge-line ${pending?'pending':''}" d="${d}" fill="none" stroke="${supply?'#9aa8a3':assumed||pending?'#b99b5d':'#63747a'}" stroke-width="${selected?'3.5':supply?'1.8':'2.2'}" ${pending?'stroke-dasharray="6 5"':''} marker-end="url(#arr)" pointer-events="none"/><title>${esc(e.from+' → '+e.to+' · '+edgeStatusLabel(e))}</title></g>`;
 }).join('');
 const info=`<g><rect x="40" y="22" width="150" height="41" rx="8" fill="#f0f3f1" stroke="#b9c5bf" stroke-dasharray="5 4"/><text x="115" y="47" text-anchor="middle" font-size="11" fill="#61736b" font-weight="700">План производства</text><path d="M190,43 H218" stroke="#7d8f85" stroke-width="1.5" stroke-dasharray="5 4" marker-end="url(#infoArr)"/><rect x="220" y="22" width="155" height="41" rx="8" fill="#f0f3f1" stroke="#b9c5bf" stroke-dasharray="5 4"/><text x="297" y="47" text-anchor="middle" font-size="11" fill="#61736b" font-weight="700">Задание логисту</text></g>`;
 const shapes=model.nodes.map(n=>{const p=positions[n.id];if(!p)return '';const typ=n.kind;
 const isStore=typ==='source',isCustomer=typ==='customer',isQC=typ==='quality',isOperation=typ==='operation';
 const stat=opStats[n.id],unit=isOperation&&n.workers?n.cycle_s/n.workers:null;
 const isBottleneck=n.id===bottleneckId;
 const aboveTakt=isOperation&&unit>s.takt_s;
 const missingMeasurement=isOperation&&n.cycle_basis!=='observed_measurement';
 const rectFill=isBottleneck?'#f7eeec':aboveTakt?'#f7f2e7':isQC?'#eaf2ec':isStore?'#f0f3f1':isCustomer?'#f6f0df':'#fff';
 const stroke=isBottleneck?'#b66a58':aboveTakt?'#a47b3d':isQC?'#789786':isStore?'#8e9b98':isCustomer?'#c8ad68':'#849290';
 const display=n.name.replace(/^\d+\s*·\s*/,'');const words=display.split(' ');const lines=[];let line='';for(const w of words){if((line+' '+w).length>20){lines.push(line);line=w;}else{line=(line+' '+w).trim();}}if(line)lines.push(line);
 const safeLines=lines.slice(0,3);const cycle=isOperation||isQC?`Цикл: ${num(n.cycle_s)} с`:(isStore?'Комплектующие':'Приёмка');
 const code=isStore?'СКЛАД':isQC?'ОТК':isCustomer?'ЗАКАЗ':typ==='operation'?`РМ ${n.id.replace(/^o/, '')}`:n.id;
 const statusLabel=isBottleneck?'Потенциальное ограничение':aboveTakt?'Выше такта':missingMeasurement?'Нет факт. замера':'Параметры заданы';
 const statusFill=isBottleneck?'#f7e9e7':aboveTakt?'#f5eedf':'#edf1ee';
 const statusColor=isBottleneck?'#914d4a':aboveTakt?'#8f6e38':'#68777a';
 const instruction=state.showStage==='target'?(state.mapMode==='move'?'Перетащите блок или используйте стрелки клавиатуры':'Нажмите, чтобы выбрать узел материальной связи'):'Текущее состояние доступно только для просмотра';
 const queue=stat?.queue_max_tokens;
 const metricText=stat?`${num(unit,1)} с/исп. · загрузка ${num(stat.utilization_pct,1)}%`:cycle;
 const foot=stat&&queue>0?`Очередь max ${num(queue)} компл.`:missingMeasurement?'Нет факт. замера':isQC?'ОТК': 'Показатель модели';
 return `<g data-node="${esc(n.id)}" tabindex="0" role="button" aria-label="${esc(n.name)}. ${statusLabel}. ${instruction}"><rect x="${p.x}" y="${p.y}" width="148" height="70" rx="9" fill="${rectFill}" stroke="${stroke}" stroke-width="${state.selected===n.id?3:1.6}"/><text x="${p.x+11}" y="${p.y+13}" fill="#7d8a88" font-size="9" font-weight="800">${esc(code)}</text>${safeLines.map((l,i)=>`<text x="${p.x+11}" y="${p.y+28+i*13}" font-size="10.4" fill="#2e3a3e" font-weight="600">${esc(l)}</text>`).join('')}<rect x="${p.x+4}" y="${p.y+74}" width="140" height="20" rx="5" fill="${statusFill}"/><text x="${p.x+74}" text-anchor="middle" y="${p.y+88}" fill="${statusColor}" font-size="9.6" font-weight="700">${esc(metricText)}</text><text x="${p.x+74}" text-anchor="middle" y="${p.y+108}" fill="#7f8b89" font-size="9">${esc(foot)}</text><title>${esc(`${n.name}; ${cycle}; ${statusLabel}; такт ${s.takt_s} с`)}</title></g>`;
 }).join('');
 return `<svg width="${g.W}" height="${g.H+48}" viewBox="0 0 ${g.W} ${g.H+48}" aria-label="Карта потока"><defs><marker id="arr" markerWidth="6" markerHeight="6" refX="5.5" refY="3" orient="auto"><path d="M0 0L6 3L0 6" fill="none" stroke="#879492" stroke-width="1.3"/></marker><marker id="infoArr" markerWidth="7" markerHeight="7" refX="6" refY="3" orient="auto"><path d="M0 0L7 3L0 6" fill="none" stroke="#7d8f85" stroke-width="1.4"/></marker></defs>${info}${svgLines}${shapes}<text x="35" y="${g.H+33}" font-size="11" fill="#7c8987">Такт: ${num(s.takt_s)} с/ед. · транспортная партия: ${num(s.transport_batch)} · глобальное время рейса: ${num(s.travel_s||0)} с. Очереди показаны как модельный максимум; фактические ожидания не измерены.</text></svg>`;
}
function nodeInspector(model=state.model,readonly=false,result=null){
 const n=model.nodes.find(n=>n.id===state.selected)||model.nodes.find(x=>x.kind==='operation');if(!n)return '';
 const isOp=n.kind==='operation'||n.kind==='quality';
 const stat=(result?.operations||[]).find(x=>x.id===n.id);
 const unit=isOp&&n.workers?n.cycle_s/n.workers:null;
 const facts=stat?`<div class="node-kpi-grid"><div><small>Нагрузка / такт</small><b>${num(unit,1)} / ${num(model.settings.takt_s,1)} с</b></div><div><small>Загрузка модели</small><b>${num(stat.utilization_pct,1)}%</b></div><div><small>Макс. очередь</small><b>${num(stat.queue_max_tokens)} компл.</b></div><div><small>Начато / завершено</small><b>${num(stat.started)} / ${num(stat.completed)}</b></div><div><small>Расчётная мощность</small><b>${num(stat.capacity_units_hour,1)} шт./ч</b></div></div><p class="tiny">Очередь и загрузка — результаты симуляции выбранного сценария, не фактические измерения.</p>`:'<p class="tiny muted">Расчёт узла пока отсутствует. Пересчитайте выбранный сценарий.</p>';
 const status=n.cycle_basis==='observed_measurement'?'Фактический замер':n.cycle_basis==='work_standard_not_observed'?'Норматив рабочего стандарта — без фактического замера':'Сценарное значение / гипотеза';
 return `${panel('Паспорт узла','Показатели операции из выбранной модели и результата расчёта',`<div class="eyebrow">${esc(n.kind==='source'?'Склад':n.kind==='customer'?'Заказчик':n.kind==='quality'?'ОТК':'Операция')} · ${esc(n.kind==='source'?'Склад':n.kind==='customer'?'Заказчик':n.kind==='quality'?'ОТК':`Рабочее место №${n.id.replace(/^o/, '')}`)}</div><h2 style="margin-bottom:13px">${esc(n.name)}</h2>${isOp?`<div class="data-card"><h3>${num(n.cycle_s)} сек / единица</h3><p>${esc(status)}</p>${facts}</div>${readonly?`<div class="note">Исходное состояние доступно для просмотра. Для изменения сценария выберите целевое состояние.</div>`:`<hr class="divider"><div class="mini-form"><div class="field"><label>Время цикла, секунд</label><input type="number" min="1" step="1" data-node-field="cycle_s" data-node-id="${esc(n.id)}" value="${n.cycle_s}"><small>Изменение создаёт расчётный сценарий.</small></div><div class="field"><label>Число исполнителей</label><input type="number" min="1" max="16" step="1" data-node-field="workers" data-node-id="${esc(n.id)}" value="${n.workers}"></div></div>`}`:`<div class="note">Узел потока. Нормативное время здесь не задаётся.</div>`}<hr class="divider"><h3>Статус данных</h3><p class="desc">${esc(provenanceLabel(n))}</p><div style="margin-top:18px">${readonly?btn('Перейти к целевому состоянию','goto-target','small soft'):btn('Изменить параметры','goto-parameters','small soft')}</div>`)}`;
}
function stateSelector(id,stage,context,options){
 const disabled=state.demoMode;
 return `<div class="state-selector" id="${id}" role="group" aria-label="Состояние модели" data-state-context="${context}">${options.map(([value,label])=>`<button type="button" class="state-option ${stage===value?'is-active':''}" data-state-choice="${value}" data-state-context="${context}" aria-pressed="${stage===value?'true':'false'}" title="${esc(label)}" ${disabled?'disabled':''}><span class="state-option-dot" aria-hidden="true"></span><span>${esc(label)}</span></button>`).join('')}</div>`;
}
function mapView(){
 const stage=state.showStage;
 const synthetic=!isVenio(state.model);
 const current=stage==='current',shown=current?state.baseline:state.model;
 const result=current?state.baselineResult:state.result;
 const editable=stage==='target';
 const selector=stateSelector('stage-select',stage,'map',[['current','Текущее'],['ideal','Идеальное'],['target','Целевое']]);
 if(stage==='ideal')return `${header('ИДЕАЛЬНЫЙ ПОТОК','Идеальное состояние ещё не рассчитано','Для него пока не хватает фактических циклов, НЗП, транспортировок и измеренного ВПП.',btn('Карта потока','goto-map','primary'))}${disclaimer()}${panel('Идеальное состояние','Отдельный ориентир, не исходное и не целевое состояние',`<div class="section-row">${selector}</div><div class="empty">Идеальные значения не подставлены без измерений и обоснованных решений. Состояние можно сформировать после обследования потока.</div>`)}`;
 const selectedEdge=state.selectedEdgeIndex==null?null:shown.edges[state.selectedEdgeIndex];
 const mapActions=current?btn('Перейти к целевому состоянию','goto-target','primary'):btn('＋ Добавить операцию','add-operation','')+btn('▶ Симуляция','run','primary');
 const modes=editable?`<div class="map-modes" role="group" aria-label="Режим работы с картой">${btn('↔ Перемещать блоки','map-mode-move',`small ${state.mapMode==='move'?'primary':'soft'}`,`aria-pressed="${state.mapMode==='move'}"`)}${btn('↗ Редактировать связи','map-mode-edges',`small ${state.mapMode==='edges'?'primary':'soft'}`,`aria-pressed="${state.mapMode==='edges'}"`)}</div>`:'';
 const edgeActions=editable?`${btn('＋ Добавить связь','add-edge','small')}${btn('Изменить выбранную','edit-selected-edge','small soft',selectedEdge?'':'disabled')}${btn('Удалить выбранную','delete-selected-edge','small danger',selectedEdge?'':'disabled')}${btn('↶ Отменить','undo','small',state.undoStack.length?'':'disabled')}${btn('↷ Повторить','redo','small',state.redoStack.length?'':'disabled')}`:'';
 const help=current?'Текущее состояние доступно только для просмотра. Изменения целевого состояния не меняют этот базис.':state.mapMode==='edges'?'Режим связей: выберите два блока по порядку, чтобы добавить материальную связь. Нажмите стрелку, чтобы выбрать её для редактирования.':'Режим блоков: перетаскивание меняет только расположение на схеме и не меняет технологические связи.';
 const pending=state.pendingEdgeFrom?`<span class="badge grey">Начальный узел: ${esc(state.pendingEdgeFrom)} · теперь выберите конечный</span>`:'';
 const edgeSummary=selectedEdge?`<div class="note edge-summary"><b>Выбрана материальная связь:</b> ${esc(selectedEdge.from)} → ${esc(selectedEdge.to)} · ${edgeStatusLabel(selectedEdge)}${editable?`<div class="edge-actions">${btn('Изменить','edit-selected-edge','small soft')}${btn('Удалить','delete-selected-edge','small danger')}</div>`:''}</div>`:'';
 return `${header('КАРТИРОВАНИЕ ПРОЦЕССА','Карта потока создания ценности',state.model.status==='synthetic_demo'?'Изображён синтетический маршрут. Вы можете добавить собственные операции и связи; это не карта обследованного предприятия.':'Материальный поток и управление информацией показаны раздельно. Часть технологических связей пока требует подтверждения экспертом.',mapActions)}${disclaimer()}<div class="card"><div class="section-row"><div><h2 class="card-title">КПСЦ · ${stage==='current'?'Текущее состояние':'Целевое состояние · гипотеза'}</h2><p class="card-sub">Предмет: ${esc(shown.product||shown.name)} · такт ${num(shown.settings.takt_s)} с · партия ${num(shown.settings.transport_batch)} · глобальное время рейса ${num(shown.settings.travel_s||0)} с</p></div>${selector}</div>${stage!=='current'?`<div class="note" style="margin-bottom:13px"><b>Статус: гипотеза, а не подтверждённая карта.</b> Идеальное и целевое состояния требуют отдельных решений, проверки реализуемости и расчётов. Здесь показан вариант графа с текущими сценарными параметрами; окончательное картирование — после замеров и экспертного согласования.</div>`:''}<div class="info-strip"><strong>Информационный поток (не производственные зависимости)</strong><div class="info-chips">${(shown.info_flow||[]).map(f=>`<span>${esc(f.message)}</span>`).join('')||'<span>Не задан</span>'}</div></div><div class="map-tools"><span>${help}</span><div class="map-controls">${modes}${edgeActions}${editable?btn('↺ Авторасположение','reset-layout','small'):''}</div></div>${pending}${edgeSummary}<div class="workspace" id="flow-space">${graphSvg(shown,result)}</div><div class="legend"><span><i class="confirmed"></i>Подтверждённая материальная связь</span><span><i class="hyp"></i>Гипотеза связи</span><span><i class="pending"></i>Ожидает подтверждения</span><span><i class="info"></i>Информационный поток</span><span><i style="background:#ca625b"></i>Потенциальное ограничение</span><span><i style="background:#d69a42"></i>Выше такта</span></div><p class="card-sub">${current?'Текущее состояние показано как исходный базис. Раскладка и параметры этого состояния доступны только для просмотра.':'Целевое состояние редактируется отдельно от текущего; результат сравните на экране «Сравнение: было / стало». '}НЗП и очереди отражены только как модельные максимумы, рассчитанные за выбранную смену. Фактические ожидания и маршруты перевозки не измерены.</p></div><div style="height:16px"></div>${nodeInspector(shown,current,result)}`;
}
function floorView(){
 if(!isVenio(state.model))return `${header('ПЛАНИРОВКА / ДРУГОЕ ПРЕДПРИЯТИЕ','План пока не загружен','Фабрика VENIO-C не используется для этого синтетического процесса.',btn('Смотреть КПСЦ','goto-map','primary'))}${disclaimer()}${panel('Планировка другого предприятия','Привязка координат к узлам — отдельный источник данных',`<div class="empty">В этой модели нет подтверждённой планировки. Для построения диаграммы спагетти загрузите схему помещений и реальные перемещения логиста. Нельзя автоматически переносить расположение столов фабрики регулятора газа на другое предприятие.</div>`)}`;
 const positions={o9:[17,15],qc:[62,9],o2:[17,27],o7:[62,27],o4:[17,40],o5:[62,42],o3:[17,54],o1:[62,55],o6:[17,67],o8:[62,68]};
 const model=state.model;
 const items=model.nodes.filter(x=>positions[x.id]).map(n=>{let [left,top]=positions[n.id];return `<button class="table ${n.kind==='quality'?'quality':''}" data-select-node="${esc(n.id)}" style="left:${left}%;top:${top}%" title="${esc(n.name)}">${esc(n.id==='qc'?'ОТК':n.id==='wh'?'СКЛАД':n.id==='client'?'ЗАКАЗ':`РМ ${n.id.replace(/^o/, '')}`)}</button>`;}).join('');
 return `${header('ПЛАНИРОВКА','План размещения рабочих мест','Схематичное расположение учебной площадки. Это не измеренная траектория логиста.',btn('Смотреть карту потока','goto-map','primary'))}${disclaimer()}<div class="card"><div class="section-row"><div><h2 class="card-title">Фабрика процессов · учебная площадка</h2><p class="card-sub">Размер зала · 6,15 × 18,40 м</p></div><span class="badge grey">Масштаб схематичный</span></div><div class="floor-wrap"><div class="floor-plan"><div style="position:absolute;top:13px;left:0;right:0;text-align:center;font-size:11px;color:#69777a">6,15 м</div>${items}<div style="position:absolute;bottom:11px;left:0;right:0;text-align:center;font-size:11px;color:#879592">18,40 м · учебный зал</div></div><div class="floor-side"><h2>Что подтверждает схема</h2><ul class="list-clean"><li>Размещение рабочих столов, контролёра и заказчика в учебном помещении.</li><li>Размеры стола: <b>100 × 70 см, высота 82 см</b>.</li><li>В первом раунде комплектующие между местами перемещает логист на тележке и в таре.</li><li>Маршрут логиста и длины конкретных перемещений <b>не измерены</b>.</li></ul><div class="note" style="margin-top:24px"><b>Маршрут перемещений:</b> его можно оценить только после фиксации фактического маршрута и числа перевозок. Прямые линии на схеме не являются замерами.</div><hr class="divider"><p class="card-sub">План относится только к текущей учебной модели. Для других производств потребуется собственная схема.</p></div></div></div>`;
}
function field(name,key,value,info,step='1',max=''){return `<div class="field"><label for="setting-${key}">${name}</label><input id="setting-${key}" type="number" step="${step}" min="0" ${max?`max="${max}"`:''} data-setting="${key}" value="${value===null?'':value}" placeholder="Нет данных" class="${value===null?'missing':''}"><small>${info}</small></div>`;}
function parameterView(){
 const s=state.model.settings;
 const cols=state.model.nodes.filter(n=>n.kind==='operation'||n.kind==='quality');
 return `${header('ДАННЫЕ / ПАРАМЕТРЫ','Конфигурация целевого сценария','Здесь редактируется только выбранное целевое состояние. Исходное текущее состояние остаётся базисом сравнения.',btn('Сбросить целевой сценарий к исходному','reset','small danger')+btn('Пересчитать целевой сценарий','recalculate-target','small primary'))}${disclaimer()}<div class="note"><b>Редактируется:</b> ${esc(scenarioTitle(state.activeScenario))}. Изменения параметров создают расчётный сценарий и сохраняются отдельно от текущего состояния.</div><div class="settings-grid"><section class="card fields-card"><h2>Производственная программа</h2><p class="card-sub">Целевые значения первого раунда</p><div class="form-grid">${field('Длительность смены, сек','shift_s',s.shift_s,'Продолжительность текущей модели в секундах')}${field('Заказ, изделий','target_units',s.target_units,'Целевой спрос текущей модели')}${field('Запущено комплектов','release_units',s.release_units,'Сценарное количество запусков')}<div class="field"><label>Такт, сек/изд</label><input type="number" readonly value="${s.takt_s}" aria-label="Такт вычисляется автоматически"><small>ФДВ / заказ. Пересчитывается автоматически при изменении смены или плана.</small></div></div></section><section class="card fields-card"><h2>Межоперационная логистика</h2><p class="card-sub">Нет замеров скорости и продолжительности рейсов</p><div class="form-grid">${field('Размер транспортной партии','transport_batch',s.transport_batch,'Сценарный размер партии перевозки')}${field('Количество логистов','logists',s.logists,'Количество доступных исполнителей логистики')}${field('Время одной поездки, сек','travel_s',s.travel_s,'0 = не учитываем неизвестное время; не наблюдение') }<div class="field"><label for="transport-policy">Правило партии</label><select id="transport-policy" data-settings-select="transport_policy"><option value="exact" ${s.transport_policy==='exact'?'selected':''}>Строго по ${s.transport_batch}</option><option value="max" ${s.transport_policy==='max'?'selected':''}>Не более ${s.transport_batch}</option></select><small>Для фабрики в первом раунде — строго по 2; другие правила являются гипотезами.</small></div></div></section></div><div style="height:16px"></div>${panel(!isVenio(state.model)?'Операции пользовательского/синтетического процесса':'Нормативы по рабочим местам',!isVenio(state.model)?'Условные времена для учебного процесса':'Времена рассчитаны как сумма шагов рабочего стандарта на одну единицу',`<div class="scroll-table"><table class="data-table"><thead><tr><th>Участок</th><th>Время, сек</th><th>Исполнители</th><th>Норматив / такт</th><th>Статус данных</th></tr></thead><tbody>${cols.map(n=>`<tr><td><b>${esc(n.name)}</b></td><td><input style="max-width:93px" class="search-field" type="number" step="1" min="1" data-node-field="cycle_s" data-node-id="${esc(n.id)}" value="${n.cycle_s}"></td><td><input class="search-field" style="max-width:82px" type="number" step="1" min="1" max="16" data-node-field="workers" data-node-id="${esc(n.id)}" value="${n.workers}"></td><td>${(n.cycle_s/(s.takt_s*n.workers)).toFixed(2)} ${n.cycle_s>s.takt_s*n.workers?'<span class="badge red">Риск</span>':''}</td><td><span class="tiny muted">${esc(provenanceLabel(n))}</span></td></tr>`).join('')}</tbody></table></div>`,btn('Пересчитать целевой сценарий','recalculate-target','small primary'))}`;
}
function compareCell(name,a,b,unit='',higherGood=true){
 const diff=a===null||b===null?null:b-a;
 const good=diff===null?null:(higherGood?diff>=0:diff<=0);
 return `<tr><td><b>${name}</b></td><td>${num(a,1)}${unit}</td><td>${num(b,1)}${unit}</td><td>${diff===null?'—':`<span class="delta ${good?'':'bad'}">${diff>0?'+':''}${num(diff,1)}${unit}</span>`}</td></tr>`;
}
function scenarioView(){
 const c=state.comparison,r=state.result,b=c?.baseline||state.baselineResult,s=c?.scenario||r;
 const scenarioOptions=Object.entries(state.scenarioCatalog?.scenarios||{}).map(([id])=>`<option value="${esc(id)}" ${state.activeScenario===id?'selected':''}>${esc(scenarioTitle(id))}</option>`).join('');
 const scenarioControls=isVenio(state.baseline)?btn('Основная гипотеза · партия 2 → 1','preset-batch-one','small soft')+btn('Отдельная гипотеза · операция 8','preset-bottleneck','small soft'):btn('Применить гипотезу узкого места','preset-bottleneck','small soft');
 const metricRows=c?`${compareCell('План на смену',b.planned_units,s.planned_units,' шт',false)}${compareCell('Запущено в модель',b.released,s.released,' шт',false)}${compareCell('Завершено на ОТК',b.finished,s.finished,' шт',true)}${compareCell('Передано заказчику по модели',b.presented,s.presented,' шт',true)}${compareCell('Не передано заказчику к концу смены',b.not_transferred,s.not_transferred,' шт',false)}${compareCell('Расчётная пропускная способность модельной передачи',b.throughput_units_hour,s.throughput_units_hour,' шт/ч',true)}${compareCell('Критический путь без ожиданий',b.theoretical_critical_path_s,s.theoretical_critical_path_s,' с',false)}${compareCell('Модельное время до передачи',b.avg_flow_s,s.avg_flow_s,' с',false)}${compareCell('Модельное НЗП',b.modelled_wip_units,s.modelled_wip_units,' шт',false)}`:'';
 return `${header('СРАВНЕНИЕ СОСТОЯНИЙ','Было → Стало','Сравнение пересчитывает оба состояния. Изменения целевого сценария не меняют исходное текущее состояние.',btn('Пересчитать сравнение','compare','primary')+btn('Показать переход вживую','live-transition','soft'))}${disclaimer()}<div class="card"><div class="section-row"><div><h2 class="card-title">Целевой сценарий</h2><p class="card-sub">${esc(scenarioTitle(state.activeScenario))}. Сценарии хранятся отдельно и не объединяются автоматически.</p></div><div class="field"><label for="scenario-choice">Выбрать сценарий</label><select class="search-field" id="scenario-choice">${scenarioOptions}</select></div></div><div class="tablo">${scenarioControls}${btn('Редактировать целевой сценарий','edit-target','small')}${btn('Пересчитать целевой сценарий','recalculate-target','small primary')}${btn('Сохранить целевой сценарий','save-target','small')}${btn('Сбросить целевой сценарий к исходному','reset','small danger')}</div></div><div style="height:16px"></div><div class="grid half"><div class="card"><div class="section-row"><h2 class="card-title">Текущее состояние</h2><span class="badge grey">Неизменяемый базис</span></div><p class="card-sub">Партия ${num(state.baseline.settings.transport_batch)}; операция 8 — ${num(state.baseline.nodes.find(n=>n.id==='o8')?.cycle_s)} с; такт ${num(state.baseline.settings.takt_s)} с.</p><div class="metric"><div class="label">Передано заказчику по модели</div><div class="number">${num(b?.presented)} шт.</div></div><p class="tiny">${b?'Расчёт пересчитан для исходной модели.':'Нет расчёта.'}</p></div><div class="card"><div class="section-row"><h2 class="card-title">Целевое состояние · расчёт</h2><span class="badge green">${esc(scenarioTitle(state.activeScenario))}</span></div><p class="card-sub">Партия ${num(state.model.settings.transport_batch)}; операция 8 — ${num(state.model.nodes.find(n=>n.id==='o8')?.cycle_s)} с; такт ${num(state.model.settings.takt_s)} с.</p><div class="metric"><div class="label">Передано заказчику по модели</div><div class="number">${num(s?.presented)} шт.</div></div><p class="tiny">Клиентская приёмка и отказы здесь не рассчитываются; сценарный результат не подтверждает производственный эффект.</p></div></div><div style="height:16px"></div>${panel('Сравнение показателей','Значения относятся к одной и той же паре текущего и выбранного целевого состояния',c?`<div class="scroll-table"><table class="data-table"><thead><tr><th>Показатель</th><th>Текущее</th><th>Целевое · расчёт</th><th>Изменение</th></tr></thead><tbody>${metricRows}</tbody></table></div>`:`<div class="empty">Сценарий изменён. Нажмите «Пересчитать сравнение», чтобы получить новые результаты.</div>`)}<div style="height:16px"></div><div class="grid half">${panel('Основная гипотеза второго этапа','Меняется один параметр транспортировки',`<p class="desc">H-01: размер транспортной партии меняется с 2 на 1 изделие; цикл операции № 8 остаётся 171 с, такт — 120 с. Сейчас единый размер партии применяется ко всем материальным связям: от склада к операциям и между операциями. Время поездки — одно сценарное значение на рейс (сейчас 0 с), без маршрутных различий и обратного пути. Режим «точная партия» ждёт накопления полной партии на связи; явный сигнал на перевозку и время ожидания до запроса не моделируются. При нулевом времени поездки упорядоченная очередь событий и немедленное планирование после каждого прибытия могут дать 1 → 4 модельные передачи. Это поведение текущей абстрактной модели, а не доказательство роста выпуска в производстве.</p>`)}${panel('Отдельная гипотеза по операции 8','Не совмещается с гипотезой размера партии',`<p class="desc">H-02: операция № 8 задаётся как 120 с вместо нормативных 171 с; транспортная партия остаётся 2, такт — 120 с. Достижимость 120 с не подтверждена: нужны организационное решение, проверка метода и фактический замер. H-02 рассчитывается отдельно от H-01.</p>`)}</div>`;
}
function labView(){
 const ops=state.model.nodes.filter(n=>n.kind==='operation'||n.kind==='quality').map(n=>`<option value="${esc(n.id)}" ${n.id==='o8'?'selected':''}>${esc(n.id+' · '+n.name)}</option>`).join('');
 const rows=state.multiScenario?Object.entries(state.multiScenario.scenarios).map(([id,x])=>`<tr><td><b>${esc(scenarioTitle(id))}</b></td><td>${x.changes.map(c=>`${esc(c.parameter)}: ${num(c.before)} → ${num(c.after)}`).join('<br>')||'Без отличий от текущего'}</td><td>${num(x.result.presented)} шт.</td><td>${num(x.deltas.throughput_units_hour,1)} шт./ч</td><td>${num(x.deltas.modelled_wip_units)} комплектов</td><td>${esc(x.bottleneck_before||'—')} → ${esc(x.bottleneck_after||'—')}${x.bottleneck_migrated?'<br><span class="badge red">Узкое место переместилось</span>':''}</td></tr>`).join(''):'<tr><td colspan="6">Нажмите «Пересчитать все сценарии».</td></tr>';
 const points=state.sensitivity?.points||[];const max=Math.max(1,...points.map(x=>x.presented));
 const chart=points.length?`<div class="sensitivity-chart" role="img" aria-label="График модельных передач и узкого места">${points.map(x=>`<div class="sensitivity-point"><div class="bar-track"><span style="width:${Math.max(3,100*x.presented/max)}%"></span></div><b>${num(x.presented)} шт.</b><small>${num(x.value)} · ${esc(x.bottleneck||'—')}</small></div>`).join('')}</div><div class="scroll-table"><table class="data-table"><thead><tr><th>Значение параметра</th><th>Передачи по модели</th><th>Производительность</th><th>Модельное НЗП</th><th>Возможное узкое место</th></tr></thead><tbody>${points.map(x=>`<tr><td>${num(x.value)}</td><td>${num(x.presented)}</td><td>${num(x.throughput_units_hour,1)} шт./ч</td><td>${num(x.wip)}</td><td>${esc(x.bottleneck||'—')}</td></tr>`).join('')}</tbody></table></div>${state.sensitivity.bottleneck_migrations.length?`<p class="callout"><b>Смещение ограничения:</b> ${state.sensitivity.bottleneck_migrations.map(x=>`${esc(x.from)} → ${esc(x.to)} между ${num(x.between[0])} и ${num(x.between[1])}`).join('; ')}</p>`:'<p class="note">На проверенном диапазоне переход узкого места между операциями не обнаружен.</p>'}<p class="tiny muted">${esc(state.sensitivity.caveat)}</p>`:'<div class="empty">Задайте диапазон и выполните расчёт. Значения диапазона являются проверяемой гипотезой.</div>';
 return `${header('ПРОВЕРКА ГИПОТЕЗ','Лаборатория производственных сценариев','Все варианты сравниваются с одним неизменным AS-IS. Изменения остаются гипотезами до подтверждения замерами.',btn('Сформировать отчёт','scenario-report','soft')+btn('Пересчитать все сценарии','analyze-all','primary'))}${disclaimer()}${panel('Сравнение сценариев','H-01 и H-02 считаются независимо; комбинированный вариант меняет оба параметра',`<div class="scroll-table"><table class="data-table"><thead><tr><th>Сценарий</th><th>Изменённые параметры</th><th>Модельные передачи</th><th>Δ производительности от текущего</th><th>Δ НЗП</th><th>Узкое место: AS-IS → сценарий</th></tr></thead><tbody>${rows}</tbody></table></div><p class="tiny muted">Значения H-02 и комбинированного сценария для VENIO-C: 120 с — целевая гипотеза. Норматив операции О8 в AS-IS — 171 с.</p>`)}<div style="height:16px"></div>${panel('Анализ чувствительности','Изменяйте диапазон явно; каждая точка пересчитывается от одного текущего базиса',`<div class="form-grid"><div class="field"><label for="sensitivity-parameter">Параметр</label><select id="sensitivity-parameter"><option value="cycle_s">Время операции</option><option value="transport_batch">Транспортная партия</option><option value="workers">Число работников</option><option value="travel_s">Время перевозки</option></select></div><div class="field"><label for="sensitivity-operation">Операция</label><select id="sensitivity-operation">${ops}</select></div><div class="field"><label for="sensitivity-start">Начало диапазона</label><input id="sensitivity-start" type="number" min="1" placeholder="Введите значение"></div><div class="field"><label for="sensitivity-end">Конец диапазона</label><input id="sensitivity-end" type="number" min="1" placeholder="Введите значение"></div><div class="field"><label for="sensitivity-steps">Число точек (2–21)</label><input id="sensitivity-steps" type="number" min="2" max="21" value="5"></div></div><div style="margin:14px 0">${btn('Рассчитать диапазон','run-sensitivity','primary')}</div>${chart}`)}<div style="height:16px"></div><div class="note"><b>Как читать:</b> найденное алгоритмом ограничение ранжируется по времени операции на одного исполнителя и сопоставляется с тактом. Это аналитическая подсказка к проверке фактической очереди и хронометража.</div>`;
}
function findingsPanel(){
 const fs=state.analysis?.findings||[],recs=state.analysis?.recommendations||[];
 const findingsHtml=fs.length?fs.map(f=>`<article class="data-card"><div class="section-row"><div><div class="finding-meta"><span class="badge ${f.priority==='high'?'red':f.priority==='medium'?'amber':'grey'}">${esc(f.level||f.priority)}</span><span class="tiny muted">${esc(f.rule_id)} · ${esc(f.rule_name||'Экспертное правило')}</span></div><h3 style="margin-top:8px">${esc(f.title)}</h3></div>${f.operation_id?btn('Разобрать','link-finding','small','data-operation-id="'+esc(f.operation_id)+'" data-finding-title="'+esc(f.title)+'"'):''}</div><p><b>Основание:</b> ${esc(f.evidence)}</p><p><b>Сработавшее условие:</b> ${esc(f.condition)}</p><p><b>Что проверить:</b> ${esc(f.suggestion)}</p><p class="tiny"><b>Ограничение:</b> ${esc((f.limitations||[]).join(' '))}</p><small>Связанные инструменты: ${(f.tools||[]).map(esc).join(' · ')}</small></article>`).join('<div style="height:9px"></div>'):'<p class="card-sub">Нажмите «Обновить анализ», чтобы рассчитать признаки по открытому состоянию.</p>';
 const recommendationsHtml=recs.length?recs.map(r=>`<article class="data-card recommendation-card"><div class="section-row"><div><span class="badge grey">${esc(r.recommendation_id)}</span><h3 style="margin-top:8px">${esc(r.title)}</h3></div>${r.scenario_id?btn('Проверить гипотезу','apply-recommendation','small primary',`data-recommendation-id="${esc(r.recommendation_id)}"`):btn('Посмотреть участок','open-recommendation','small soft',`data-recommendation-id="${esc(r.recommendation_id)}"`)}</div><p><b>Почему предложена:</b> ${esc(r.why)}</p><p><b>Проблема:</b> ${esc(r.problem)}</p>${(r.parameters||[]).length?`<p><b>Изменяемые параметры:</b> ${(r.parameters||[]).map(x=>`${esc(x.name)}: ${num(x.before)} → ${x.target===null||x.target===undefined?'целевое значение не задано':num(x.target)}${x.note?' ('+esc(x.note)+')':''}`).join('; ')}</p>`:'<p><b>Параметры:</b> не изменяются до сбора фактических исходных данных.</p>'}<p><b>Показатели для проверки:</b> ${(r.expected_kpis||[]).map(esc).join(' · ')}</p><p><b>Риски и ограничения:</b> ${(r.risks||[]).map(esc).join(' · ')}</p><p><b>Как проверить:</b> ${esc(r.verification)}</p><small>${esc(r.effect_status)}</small>${r.scenario_label?`<div class="tiny muted" style="margin-top:7px">Связанный сценарий: ${esc(r.scenario_label)}</div>`:''}</article>`).join('<div style="height:9px"></div>'):'<p class="card-sub">Для выбранного состояния пока нет сформированных рекомендаций.</p>';
 return `<section class="card"><div class="section-row"><div><h2 class="card-title">Диагностика по правилам</h2><p class="card-sub">Каждое срабатывание содержит ID правила, условие, фактические параметры выбранной модели и ограничение интерпретации.</p></div>${btn('Обновить анализ','refresh-analysis','small primary')}</div><div style="height:12px"></div>${findingsHtml}</section><div style="height:14px"></div><section class="card"><div class="section-row"><div><h2 class="card-title">Рекомендации и проверка гипотез</h2><p class="card-sub">Рекомендация не считается подтверждённым эффектом. Сценарий открывается только как расчётная проверка.</p></div></div><div style="height:12px"></div>${recommendationsHtml}</section>`;
}
function assistantMarkdown(value){
 const blocks=[];let source=String(value??'').replace(/```([\w-]*)\n([\s\S]*?)```/g,(_,lang,code)=>{const token=`@@CODE${blocks.length}@@`;blocks.push(`<pre><code>${esc(code.trimEnd())}</code></pre>`);return token;});
 source=esc(source);const lines=source.split(/\r?\n/),out=[];let listType=null,listItems=[];
 const inline=text=>text.replace(/`([^`]+)`/g,'<code>$1</code>').replace(/\*\*([^*]+)\*\*/g,'<strong>$1</strong>').replace(/\*([^*]+)\*/g,'<em>$1</em>').replace(/~~([^~]+)~~/g,'<del>$1</del>');
 const flushList=()=>{if(listType){out.push(`<${listType}>${listItems.map(x=>`<li>${inline(x)}</li>`).join('')}</${listType}>`);listType=null;listItems=[];}};
 for(let i=0;i<lines.length;i++){const line=lines[i],trim=line.trim();if(!trim){flushList();continue;}
  if(/^@@CODE\d+@@$/.test(trim)){flushList();out.push(trim);continue;}
  if(/^\|.*\|$/.test(trim)&&i+1<lines.length&&/^\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)+\|?$/.test(lines[i+1].trim())){flushList();const head=trim.split('|').slice(1,-1).map(x=>inline(x.trim()));i+=2;const rows=[];while(i<lines.length&&/^\|.*\|$/.test(lines[i].trim())){rows.push(lines[i].trim().split('|').slice(1,-1).map(x=>inline(x.trim())));i++;}i--;out.push(`<div class="assistant-table-wrap"><table><thead><tr>${head.map(x=>`<th>${x}</th>`).join('')}</tr></thead><tbody>${rows.map(row=>`<tr>${head.map((_,j)=>`<td>${row[j]||''}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`);continue;}
  const unordered=trim.match(/^[-*+]\s+(.+)$/),ordered=trim.match(/^\d+[.)]\s+(.+)$/);if(unordered||ordered){const type=unordered?'ul':'ol';if(listType!==type){flushList();listType=type;}listItems.push((unordered||ordered)[1]);continue;}flushList();
  const h=trim.match(/^(#{1,4})\s+(.+)$/);if(h){const level=h[1].length;out.push(`<h${level+2}>${inline(h[2])}</h${level+2}>`);continue;}
  if(/^([-*_])\1\1+$/.test(trim)){out.push('<hr>');continue;}
  out.push(`<p>${inline(trim)}</p>`);
 }
 flushList();let html=out.join('');html=html.replace(/@@CODE(\d+)@@/g,(_,i)=>blocks[Number(i)]||'');return html;
}
function assistantHistoryDate(value){const date=new Date(value);return Number.isNaN(date.getTime())?'':date.toLocaleString('ru-RU',{day:'2-digit',month:'short',hour:'2-digit',minute:'2-digit'});}
function assistantStatusMarkup(){const s=state.assistantStatus||{};const key=s.state||'not_checked';const label=key==='connected'?'Модель ответила':key==='ready'?'Модель доступна':key==='not_configured'?'Не настроено':key==='model_missing'?'Модель не установлена':key==='ollama_unavailable'?'Ollama не запущена':key==='error'?'Ошибка подключения':'Проверка статуса';const cls=key==='connected'||key==='ready'?'ok':key==='not_configured'||key==='error'||key==='model_missing'||key==='ollama_unavailable'?'error':'pending';return `<span class="qwen-state ${cls}"><i></i>${esc(label)}</span><span class="qwen-model">${esc(s.model||'Qwen')} · ${esc(s.provider||'provider')}</span>${s.message?`<small class="qwen-status-note">${esc(s.message)}</small>`:''}<button type="button" class="qwen-refresh" data-action="assistant-refresh-status" aria-label="Проверить подключение Ollama">↻ Проверить подключение</button>`;}
function assistantMessagesMarkup(){if(!state.assistantMessages?.length)return `<div class="assistant-welcome"><div class="assistant-mark">А</div><h2>Здравствуйте. Я — Анастасия ИИ.</h2><p>Задайте вопрос обычным языком. При необходимости я обращусь к расчётам, KPI, карте КПСЦ и экспертной системе текущего проекта.</p><div class="assistant-examples">${['Проанализируй текущее состояние производства','Какие узкие места сейчас наиболее критичны?','Почему операция 8 ограничивает поток?','Сравни AS-IS и TO-BE','Какие потери можно сократить в первую очередь?','Объясни основные производственные KPI'].map(q=>`<button type="button" class="assistant-example" data-assistant-example="${esc(q)}">${esc(q)}</button>`).join('')}</div></div>`;
 return state.assistantMessages.map(m=>`<article class="assistant-message ${m.role==='user'?'user':'bot'}"><div class="assistant-avatar">${m.role==='user'?'Вы':'А'}</div><div class="assistant-message-body"><div class="assistant-message-label">${m.role==='user'?'Вы':'Анастасия ИИ'}</div><div class="assistant-markdown">${m.role==='assistant'?assistantMarkdown(m.content):`<p>${esc(m.content)}</p>`}</div></div></article>`).join('');}
function assistantChatPanel(full=true){
 const conversations=state.assistantConversations||[];const worker=state.user?.role==='worker';
 return `<section class="card assistant-card ${full?'assistant-card-full':''}"><div class="assistant-topline"><div><div class="eyebrow">ПРОИЗВОДСТВЕННЫЙ ИНТЕЛЛЕКТ</div><h2 class="card-title">Анастасия ИИ</h2><p class="card-sub">Локальная Qwen через Ollama · инструменты проекта · контекст ваших диалогов</p></div><div class="qwen-status">${assistantStatusMarkup()}</div></div>
 <div class="assistant-layout ${full?'':'assistant-layout-worker'}">${full?`<aside class="assistant-history"><button class="btn primary assistant-new" data-action="assistant-new">＋ Новый диалог</button><div class="assistant-history-title">История диалогов</div>${conversations.map(c=>`<button type="button" class="assistant-history-item ${c.id===state.assistantConversationId?'active':''}" data-assistant-chat="${esc(c.id)}" title="${esc(c.title||'Новый диалог')}" aria-current="${c.id===state.assistantConversationId?'true':'false'}"><b>${esc(c.title||'Новый диалог')}</b><small>${esc(assistantHistoryDate(c.updated_at))}</small></button>`).join('')||'<p class="empty">История пока пуста</p>'}</aside>`:''}
 <div class="assistant-conversation"><div class="assistant-conversation-head"><span>Контекст: ${worker?'назначенный участок':esc(state.projectName||'текущий проект')}</span>${full?`<button class="text-link" type="button" data-action="assistant-delete" ${state.assistantConversationId?'':'disabled'}>Очистить диалог</button>`:`<button class="text-link" type="button" data-action="assistant-new">＋ Новый диалог</button>`}</div>
 ${!full&&conversations.length?`<div class="assistant-worker-history">${conversations.slice(0,5).map(c=>`<button type="button" class="assistant-history-item ${c.id===state.assistantConversationId?'active':''}" data-assistant-chat="${esc(c.id)}">${esc(c.title||'Новый диалог')}</button>`).join('')}</div>`:''}
 <div class="assistant-messages" id="assistant-messages" aria-live="polite">${assistantMessagesMarkup()}${state.assistantBusy?`<article class="assistant-message bot"><div class="assistant-avatar">А</div><div class="assistant-message-body"><div class="assistant-message-label">Анастасия ИИ · отвечает</div><div class="assistant-typing"><i></i><i></i><i></i></div></div></article>`:''}</div>
 ${state.assistantError?`<div class="assistant-error"><b>Не удалось получить ответ от Qwen.</b><p>${esc(state.assistantError)}</p><button class="btn small" data-action="assistant-retry" ${state.assistantBusy||!state.assistantLastQuestion?'disabled':''}>Повторить запрос</button></div>`:''}
 <form id="assistant-message-form" class="assistant-composer"><textarea id="assistant-message" aria-label="Сообщение Анастасии ИИ" rows="2" maxlength="10000" placeholder="Напишите вопрос о производственном процессе…" ${state.assistantBusy?'disabled':''} required></textarea><div class="assistant-composer-foot"><span>Enter — отправить · Shift+Enter — новая строка</span><button class="btn primary" aria-label="Отправить сообщение" type="submit" ${state.assistantBusy?'disabled':''}>${state.assistantBusy?'Отвечает…':'Отправить ↑'}</button></div></form>
 <details class="assistant-capabilities"><summary>Возможности Анастасии</summary><p>По запросу ассистент получает через backend сводку производства, операции, KPI, потенциальные узкие места, сравнение моделей, сценарии и результаты экспертной диагностики. Набор доступных данных зависит от роли и заполненности исходной модели.</p></details><p class="assistant-disclaimer">Анастасия использует разрешённые данные проекта и не изменяет параметры. Расчётные показатели не выдаются за фактические производственные измерения.</p></div></div></section>`;
}
function assistantView(){return `${header('ИИ-АССИСТЕНТ','Анастасия ИИ','Интеллектуальный диалог по производству, картам КПСЦ, KPI и сценариям. Ответы строятся на базе Qwen и проверяемых инструментов backend.')}${assistantChatPanel(true)}`;}
async function loadAssistantWorkspace(force=false){
 const projectId=state.user?.role==='worker'?'venio-c':state.user?.demo_preview?'demo-preview':(state.projectId||'venio-c');
 if(!force&&state.assistantLoadedProjectId===projectId&&state.assistantConversationId)return;
 try{
  state.assistantStatus=await api('assistant/status');
  const data=await api(`assistant/conversations?project_id=${encodeURIComponent(projectId)}`);state.assistantConversations=data.conversations||[];
  let current=state.assistantConversations.find(c=>c.id===state.assistantConversationId)||state.assistantConversations[0];
  if(!current){const created=await api('assistant/conversations',{project_id:projectId});current=created.conversation;state.assistantConversations.unshift(current);}
  state.assistantConversationId=current.id;state.assistantConversationProjectId=current.project_id;state.assistantLoadedProjectId=projectId;
  const history=await api(`assistant/history?conversation_id=${encodeURIComponent(current.id)}`);state.assistantMessages=history.messages||[];state.assistantError='';
 }catch(err){state.assistantError=err.message;state.assistantStatus=state.assistantStatus||{state:'error',model:'Qwen',message:err.message};}
}
async function createAssistantConversation(){const projectId=state.user?.role==='worker'?'venio-c':state.user?.demo_preview?'demo-preview':(state.projectId||'venio-c');const result=await api('assistant/conversations',{project_id:projectId});state.assistantConversationId=result.conversation.id;state.assistantConversationProjectId=projectId;state.assistantConversations=[result.conversation,...(state.assistantConversations||[])];state.assistantMessages=[];state.assistantLastQuestion='';state.assistantError='';}
async function openAssistantConversation(id){const item=(state.assistantConversations||[]).find(c=>c.id===id);if(!item)throw new Error('Диалог не найден в вашей истории');state.assistantConversationId=id;state.assistantConversationProjectId=item.project_id;const result=await api(`assistant/history?conversation_id=${encodeURIComponent(id)}`);state.assistantMessages=result.messages||[];state.assistantError='';state.assistantLastQuestion='';}
async function sendAssistantMessage(question,retry=false){
 question=String(question||'').trim();if(!question||state.assistantBusy)return;
 if(!state.assistantConversationId)await loadAssistantWorkspace(true);
 if(!state.assistantConversationId){state.assistantError='Не удалось создать диалог. Обновите страницу и повторите попытку.';render();return;}
 state.assistantBusy=true;state.assistantError='';state.assistantLastQuestion=question;
 if(!retry)state.assistantMessages.push({role:'user',content:question,local:true});
 render();
 try{
  const result=await api('assistant',{conversation_id:state.assistantConversationId,question});
  state.assistantMessages=state.assistantMessages.filter(m=>!m.local);
  state.assistantMessages.push({role:'assistant',content:result.answer});
  state.assistantStatus={...(state.assistantStatus||{}),state:'connected',configured:true,model:result.model,provider:result.provider,message:'Последний запрос к локальной модели выполнен успешно.'};
  const current=(state.assistantConversations||[]).find(c=>c.id===state.assistantConversationId);if(current){current.title=current.title==='Новый диалог'?question.slice(0,64):current.title;current.updated_at=new Date().toISOString();}
 }catch(err){state.assistantError=err.message;try{state.assistantStatus=await api('assistant/status');}catch(_){} }
 finally{state.assistantBusy=false;render();}
}
function readOnlyDiagnosticsView(){
 const label=state.dashboardStage==='current'?'AS-IS · исходный базис':scenarioTitle(state.activeScenario)+' · целевая гипотеза';
 return `${header('ПРОИЗВОДСТВЕННЫЙ АНАЛИЗ','Проблемы и рекомендации','Просмотр диагностических оснований и рекомендаций. Редактирование рабочих инструментов доступно только аналитикам и администраторам.')}${disclaimer()}<div class="note"><b>Выбранное состояние:</b> ${esc(label)}</div>${findingsPanel()}<section class="card" style="margin-top:14px"><div class="assistant-box"><div class="assistant-mark">А</div><div class="assistant-content"><b>Анастасия ИИ · Qwen + экспертная система</b><p>Свободный диалог с контекстом проекта и доступом к разрешённым инструментам аналитики.</p><button class="btn primary" data-action="assistant-open">Открыть диалог с Анастасией ИИ</button></div></div></section>`;
}
function diagnosticsView(){
 const tools=state.tools;
 const diagnosticModel=state.dashboardStage==='current'?state.baseline:state.model;
 const diagnosticLabel=state.dashboardStage==='current'?'AS-IS · исходный базис':scenarioTitle(state.activeScenario)+' · целевая гипотеза';
 const why=Array.from({length:5},(_,i)=>{const prev=tools.why?.[i-1]||'';const question=i===0?'Шаг 1 · Почему возникла проблема?':`Шаг ${i+1} · Почему после ответа: «${prev||'Сначала заполните предыдущий шаг'}»?`;return `<div class="field"><label data-why-label="${i}">${esc(question)}</label><input data-tool="why.${i}" data-why-step="${i}" ${i>0&&!prev.trim()?'disabled':''} value="${esc(tools.why?.[i]||'')}" placeholder="${i===0?'Опишите наблюдаемую проблему':'Укажите проверяемую причину'}"></div>`;}).join('');
 const fish=FISHBONE_CATEGORIES.map((category,index)=>{
  const items=tools.fishbone?.[category]||[];
  const causes=items.map((item,i)=>`<div class="cause-card"><div class="cause-head"><b>Причина ${i+1}</b><button type="button" class="btn small danger" data-fishbone-delete="${esc(category)}" data-fishbone-index="${i}" aria-label="Удалить причину">Удалить</button></div><div class="field"><label>Фактор или наблюдение</label><textarea rows="2" maxlength="1000" data-fishbone-category="${esc(category)}" data-fishbone-index="${i}" data-fishbone-field="text" placeholder="Опишите конкретное наблюдение">${esc(item.text)}</textarea></div><div class="field"><label>Статус причины</label><select data-fishbone-category="${esc(category)}" data-fishbone-index="${i}" data-fishbone-field="status"><option value="unverified" ${item.status!=='verified'?'selected':''}>Предполагаемая, не проверена</option><option value="verified" ${item.status==='verified'?'selected':''}>Подтверждена свидетельством</option></select></div><div class="field"><label>Комментарий или свидетельство</label><input maxlength="500" data-fishbone-category="${esc(category)}" data-fishbone-index="${i}" data-fishbone-field="evidence" value="${esc(item.evidence)}" placeholder="Наблюдение, запись или ссылка на замер"></div></div>`).join('');
  return `<section class="fish-category"><div class="section-row"><div><h3>${category[0].toUpperCase()+category.slice(1)}</h3><span class="table-status">${countLabel(items.length,['причина','причины','причин'])}</span></div>${btn('＋ Причина','add-fishbone-cause','small soft',`data-category="${esc(category)}"`)}</div>${causes||'<p class="card-sub">Причины пока не добавлены.</p>'}</section>`;
 }).join('');
 const problemLabel=(tools.problem?.description||'Проблема').trim().slice(0,14)||'Проблема';
 const steps=[['d1','Команда и роли'],['d2','Описание проблемы'],['d3','Временные меры'],['d4','Анализ причин'],['d5','Постоянное решение'],['d6','Проверка результата'],['d7','Предупреждение повторения'],['d8','Итог команды']];
 const d8form=steps.map(([key,title])=>`<div class="d8-step"><h3>${title}</h3><div class="field"><label>Запись команды</label><textarea rows="3" data-tool="d8.${key}" placeholder="Заполните по результатам разбора">${esc(tools.d8?.[key]||'')}</textarea></div><div class="field"><label>Ответственный</label><input data-tool="d8.owner_${key}" value="${esc(tools.d8?.[`owner_${key}`]||'')}" placeholder="Имя или роль участника"></div></div>`).join('');
 const operations=diagnosticModel.nodes.filter(n=>n.kind==='operation').map(n=>`<option value="${esc(n.id)}" ${tools.problem.operation_id===n.id?'selected':''}>${esc(n.id+' · '+n.name)}</option>`).join('');
 return `${header('АНАЛИЗ ПРИЧИН','Разбор проблем в этой же смене','Записи сохраняются в базе проекта по мере ввода. Предполагаемые причины не считаются коренными без подтверждения.',btn('Спросить Анастасию ИИ','assistant-focus','primary'))}${disclaimer()}<div class="note diagnostic-context"><b>Контекст экспертного анализа:</b> ${esc(diagnosticLabel)} · ${esc(diagnosticModel.name||diagnosticModel.product||'модель')}. <div class="diagnostic-stage"><span class="state-control-label">Состояние анализа</span>${stateSelector('dashboard-stage',state.dashboardStage,'dashboard',[['current','AS-IS'],['target','Сценарий']])}</div></div>${findingsPanel()}<div style="height:16px"></div>${panel('Проблема и операция','Единый контекст для цепочки причин, диаграммы и бланка 8D',`<div class="form-grid"><div class="field"><label>Описание наблюдаемой проблемы</label><textarea rows="3" maxlength="1200" data-tool="problem.description" placeholder="Укажите симптом и условие обнаружения">${esc(tools.problem?.description||'')}</textarea></div><div class="field"><label>Операция или участок</label><select data-tool="problem.operation_id"><option value="">Не выбрано</option>${operations}</select></div></div>`)}<div style="height:16px"></div><div class="grid half">${panel('Цепочка «5 почему»','Каждый следующий шаг связан с предыдущим ответом',`<div class="why-chain">${why}</div><div class="card-sub">Ответы — это ход анализа. Проверяйте каждую причину наблюдениями и данными.</div>`)}${panel('Диаграмма причин и следствий','Шесть групп факторов. Подтверждённая причина требует свидетельства.',`<div class="fishbone-visual"><svg viewBox="0 0 500 190" role="img" aria-label="Диаграмма причин и следствий с шестью группами факторов"><path class="fishbone-spine" d="M25 94H410"/><path class="fishbone-head" d="M410 94l-19-12v24z"/>${FISHBONE_CATEGORIES.map((c,i)=>{const x=90+i%3*120,y=i<3?29:158,anchorY=i<3?81:108;return `<path class="fishbone-rib" d="M${x} ${anchorY}L${x} ${i<3?y+5:y-12}"/><text x="${x}" y="${i<3?y:y+12}" text-anchor="middle">${esc(c[0].toUpperCase()+c.slice(1))}</text>`;}).join('')}<ellipse cx="455" cy="94" rx="41" ry="32"/><title>${esc(tools.problem?.description||'Проблема не описана')}</title><text x="455" y="91" text-anchor="middle">${esc(problemLabel)}</text><text x="455" y="107" text-anchor="middle">→</text></svg></div><div class="fishbone-grid">${fish}</div>`)}</div><div style="height:16px"></div>${panel('Бланк 8D','Рабочая запись команды по восьми шагам',`<div class="grid half">${d8form}</div><div class="form-grid" style="margin-top:16px"><div class="field"><label>Номер гипотезы (текстовая отметка)</label><input data-tool="d8.hypothesis_id" value="${esc(tools.d8?.hypothesis_id||'')}" placeholder="Сверьте с реестром команды; автоматической связи нет"></div><div class="field"><label>Способ проверки эффективности</label><textarea rows="2" data-tool="d8.verification_method" placeholder="Показатель, исходные условия и критерий">${esc(tools.d8?.verification_method||'')}</textarea></div></div>`,btn('Сохранить разбор','save-tools','small primary'))}<div style="height:16px"></div>${panel('Анастасия ИИ','Qwen и инструменты производственной аналитики',`<p>Для вопросов по выбранной модели, картам КПСЦ и сценариям откройте отдельный диалог. История будет сохранена для вашей учётной записи.</p>${btn('Перейти к Анастасии ИИ','assistant-open','small primary')}`)}`;
}
function financeView(){const s=state.model.settings,r=state.result,items=[['Выручка с изделия, ₽','unit_sale_price','Не предоставлена'],['Материалы на один запуск, ₽','unit_material_cost','Не предоставлена'],['Труд в смену, ₽','labor_cost_shift','Не предоставлена'],['Логистика в смену, ₽','logistic_cost_shift','Не предоставлена'],['Прочие расходы в смену, ₽','overhead_cost_shift','Не предоставлены']];
 return `${header('СТОИМОСТЬ / ПРИБЫЛЬ','Экономика без выдуманных чисел','Отсутствующие финансовые ставки нельзя автоматически заменять нулём. Расчёт откроется только после ввода всех исходных значений.',btn('▶ Рассчитать','run','primary'))}${disclaimer()}<div class="grid cols"><section class="card fields-card"><h2>Ввод финансовых параметров</h2><p class="card-sub">Поля необязательны. Для каждой ставки укажите подтверждённое значение или оставьте поле пустым.</p><div class="form-grid" style="margin-top:19px">${items.map(([name,key,info])=>field(name,key,s[key],info,'0.01')).join('')}</div></section>${panel('Предварительный результат','Расчёт на сценарно введённых ставках',r?.financial.status==='calculated'?`<div class="metric"><div class="label">Модельная прибыль</div><div class="number">${num(r.financial.profit,2)} ₽</div></div><p class="tiny">Выручка считается по количеству изделий, переданных заказчику в модели. Фактическая приёмка заказчиком не моделируется.</p><table class="data-table"><tbody>${[['Выручка по модельным передачам',r.financial.revenue],['Материалы',r.financial.materials],['Труд',r.financial.labor],['Логистика',r.financial.logistics],['Прочие',r.financial.overhead]].map(([k,v])=>`<tr><td>${k}</td><td>${num(v,2)} ₽</td></tr>`).join('')}</tbody></table>`:`<div class="empty">Недостаточно исходных финансовых данных для расчёта прибыли. Пока это корректный результат: <b>«нет данных»</b>, а не 0 ₽.</div>`)}</div>`;
}
async function run(quiet=false){if(state.running)return false;state.running=true;syncBusyButtons();paintSaveStatus();try{state.result=await api('simulate',state.model);state.dirty=false;state.dashboardStage='target';state.showStage='target';await refreshExpertAnalysis();if(!quiet)toast('Целевой сценарий пересчитан. Результат является расчётным.');return true;}catch(err){toast(`Не удалось пересчитать целевой сценарий: ${err.message}`);return false;}finally{state.running=false;syncBusyButtons();paintSaveStatus();}}
async function saveTargetScenario(){if(state.savingTarget||state.running)return false;state.savingTarget=true;syncBusyButtons();try{if(!await run(true))return false;state.dashboardStage='target';state.showStage='target';const saved=await saveWorkspace();toast(saved?'Целевой сценарий пересчитан и сохранён.':'Целевой сценарий пересчитан, но сохранить его не удалось.');render();return saved;}finally{state.savingTarget=false;syncBusyButtons();}}
async function applyModelChange(mutator,message){
 if(state.demoMode){toast('В демо-режиме редактирование отключено. Выйдите из демонстрации, чтобы менять проект.');return false;}
 if(state.running)return false;
 state.running=true;syncBusyButtons();paintSaveStatus();
 try{
  const before=clone(state.model),proposed=clone(state.model);mutator(proposed);
  await api('validate',proposed);
  const result=await api('simulate',proposed);
  state.undoStack.push(before);if(state.undoStack.length>50)state.undoStack.shift();state.redoStack=[];
  state.model=proposed;updateWorkingScenario(proposed);state.result=result;state.comparison=null;state.dirty=false;state.showStage='target';state.dashboardStage='target';
  await refreshExpertAnalysis();
  const saved=await saveWorkspace();render();toast(saved?message+' · расчёт и сохранение выполнены':message+' · расчёт готов, но сохранить в базе не удалось');return saved;
 }finally{state.running=false;syncBusyButtons();paintSaveStatus();}
}
async function restoreHistory(from,to,message){
 if(state.running)return false;state.running=true;syncBusyButtons();paintSaveStatus();
 try{
 const next=from[from.length-1];if(!next)return;
 const current=clone(state.model);await api('validate',next);const result=await api('simulate',next);
 from.pop();to.push(current);state.model=clone(next);updateWorkingScenario(state.model);state.result=result;state.comparison=null;state.dirty=false;state.showStage='target';state.dashboardStage='target';
 await refreshExpertAnalysis();
 const saved=await saveWorkspace();render();toast(saved?message+' · база проекта обновлена':message+' · восстановлено в памяти, но сохранить в базе не удалось');return saved;
 }finally{state.running=false;syncBusyButtons();paintSaveStatus();}
}
function workspacePayload(){if(state.scenarioCatalog){state.scenarioCatalog.active=state.activeScenario;state.scenarioCatalog.scenarios[state.activeScenario]=clone(state.model);}return {project_id:state.projectId,project_name:state.projectName,project_product:state.projectProduct,model:state.model,baseline:state.baseline,snapshots:{'Текущее':state.baseline,'Целевое':state.model},scenario_catalog:state.scenarioCatalog,dashboard_stage:state.dashboardStage,tools:state.tools};}
async function saveWorkspace(){
 if(!state.dbReady)return false;
 if(state.savingPromise){state.saveQueued=true;return state.savingPromise;}
 state.saveStatus='saving';paintSaveStatus();syncBusyButtons();
 const payload=workspacePayload(),serialized=JSON.stringify(payload);
 state.savingPromise=(async()=>{
  let success=false;
  try{
   await api('workspace',payload);
   const current=JSON.stringify(workspacePayload());success=current===serialized;
   state.saveStatus=success?'saved':'pending';if(success)state.toolsDirty=false;else state.saveQueued=true;
   paintSaveStatus();return success;
  }catch(e){state.saveStatus='error';paintSaveStatus();toast('Не удалось сохранить в базе: '+e.message);return false;}
  finally{
   state.savingPromise=null;syncBusyButtons();
   if(state.saveQueued){state.saveQueued=false;clearTimeout(toolSaveTimer);toolSaveTimer=setTimeout(saveWorkspace,50);}
  }
 })();return state.savingPromise;
}
let toolSaveTimer;
function saveToolInputs(){if(state.demoMode)return;clearTimeout(toolSaveTimer);state.toolsDirty=true;state.saveStatus='pending';paintSaveStatus();toolSaveTimer=setTimeout(saveWorkspace,350);}
window.addEventListener('pagehide',()=>{if(state.demoMode||!state.toolsDirty||!state.dbReady)return;clearTimeout(toolSaveTimer);try{fetch('/api/v1/workspace',{method:'POST',headers:{'Content-Type':'application/json'},credentials:'same-origin',keepalive:true,body:JSON.stringify(workspacePayload())});}catch(_){/* Резервная запись перед закрытием браузера; штатный путь — обычное автосохранение. */}});
function redrawMapOnly(){
 const space=$('#flow-space');if(!space)return;
 // Перерисовывайте только SVG, сохраняя положение прокрутки, боковую панель и инспектор.
 const current=state.showStage==='current';space.innerHTML=graphSvg(current?state.baseline:state.model,current?state.baselineResult:state.result);
}
let drag=null,skipClickUntil=0,skipClickNode=null;
// Событие указателя нужно захватывать на СТАБИЛЬНОЙ рабочей области: сам SVG
// пересоздаётся во время перетаскивания, поэтому его захват может теряться.
document.addEventListener('pointerdown',event=>{
 const group=event.target.closest?.('#flow-space svg [data-node]');
 if(state.demoMode||!group||state.showStage!=='target'||state.mapMode!=='move'||(event.pointerType==='mouse'&&event.button!==0))return;
 const space=$('#flow-space'),svg=group.closest('svg');
 const id=group.dataset.node,shown=state.showStage==='current'?state.baseline:state.model;
 const coords=graphGeometry(shown).positions[id];
 const rect=svg.getBoundingClientRect();
 if(!coords||!rect.width||!rect.height)return;
 drag={id,initialX:coords.x,initialY:coords.y,startX:event.clientX,startY:event.clientY,
       scaleX:svg.viewBox.baseVal.width/rect.width,scaleY:svg.viewBox.baseVal.height/rect.height,
       moved:false,pointerId:event.pointerId,space,beforeModel:clone(state.model)};
 try{space.setPointerCapture(event.pointerId);}catch(_){/* Резервный вариант: обработчики на document. */}
});
document.addEventListener('pointermove',event=>{
 if(!drag||event.pointerId!==drag.pointerId)return;
 const dx=(event.clientX-drag.startX)*drag.scaleX;
 const dy=(event.clientY-drag.startY)*drag.scaleY;
 if(!drag.moved&&Math.hypot(dx,dy)<5)return;
 if(!drag.moved){drag.moved=true;state.selected=drag.id;drag.space.classList.add('is-dragging');}
 // Это ТОЛЬКО координаты отображения; не изменяйте узлы и связи.
 const p={x:Math.round(Math.max(15,Math.min(9500,drag.initialX+dx))),
          y:Math.round(Math.max(72,Math.min(9500,drag.initialY+dy)))};
 (state.model.kpsc_layout||(state.model.kpsc_layout={}))[drag.id]=p;
 redrawMapOnly();event.preventDefault();
},{passive:false});
function finishDrag(event,cancel=false){
 if(!drag||event.pointerId!==drag.pointerId)return;
 const d=drag;drag=null;
 d.space.classList.remove('is-dragging');
 try{if(d.space.hasPointerCapture(d.pointerId))d.space.releasePointerCapture(d.pointerId);}catch(_){/* Захват указателя может быть потерян. */}
 if(cancel){if(d.moved){state.model=d.beforeModel;redrawMapOnly();}return;}
 if(d.moved){
  state.undoStack.push(d.beforeModel);if(state.undoStack.length>50)state.undoStack.shift();state.redoStack=[];
  skipClickUntil=Date.now()+350;skipClickNode=d.id;
  updateWorkingScenario(state.model);state.dashboardStage='target';state.comparison=null;saveWorkspace();toast('Блок перемещён; технологические связи не изменены.');render();
 }else{state.selected=d.id;render();}
}
document.addEventListener('pointerup',event=>finishDrag(event));
document.addEventListener('pointercancel',event=>finishDrag(event,true));
async function compareScenario(){if(state.running)return false;state.running=true;syncBusyButtons();paintSaveStatus();state.dashboardStage='target';state.showStage='target';try{const comparison=await api('compare',{baseline:state.baseline,scenario:state.model});state.comparison=comparison;state.baselineResult=comparison.baseline;state.result=comparison.scenario;state.dirty=false;const saved=state.demoMode?true:await saveWorkspace();toast(state.demoMode?'Сравнение выполнено временно в демонстрации.':saved?'Текущее и целевое состояния пересчитаны; открыто целевое.':'Расчёты выполнены, но выбор состояния не удалось сохранить.');render();return saved;}catch(e){toast(`Не удалось сравнить состояния: ${e.message}`);return false;}finally{state.running=false;syncBusyButtons();paintSaveStatus();}}
function exportFile(name,obj){const blob=new Blob([JSON.stringify(obj,null,2)],{type:'application/json;charset=utf-8'});const url=URL.createObjectURL(blob);let a=document.createElement('a');a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),500);}
function showModal(title,body,controls){const popup=document.createElement('div');popup.id='dialog';popup.style.cssText='position:fixed;inset:0;background:#20292d99;z-index:20;display:grid;place-items:center;padding:20px';popup.innerHTML=`<div class="card" style="max-width:510px;width:100%;box-shadow:0 30px 80px #10193850"><h2>${title}</h2><div>${body}</div><div style="display:flex;gap:9px;justify-content:flex-end;margin-top:24px">${btn('Закрыть','close-dialog')}${controls||''}</div></div>`;document.body.appendChild(popup);}
function addOperationDialog(){const options=state.model.edges.map((e,i)=>({...e,idx:i})).filter(e=>!state.model.nodes.some(n=>n.id===e.from&&n.kind==='quality')&&!state.model.nodes.some(n=>n.id===e.to&&n.kind==='customer')).map(e=>`<option value="${e.idx}">${esc(e.from)} → ${esc(e.to)}</option>`).join('');showModal('Добавить операцию в маршрут',`<p class="desc">Новый узел вставится между существующими узлами. Значения новой операции считаются синтетическими, пока не указаны источник и замеры.</p><div class="field" style="margin-top:16px"><label>Название операции</label><input id="new-name" maxlength="120" placeholder="Например, упаковка"></div><div class="field" style="margin-top:12px"><label>Время цикла, секунд</label><input id="new-cycle" type="number" min="1" step="1" value="60"></div><div class="field" style="margin-top:12px"><label>Вставить между</label><select id="new-parent">${options}</select></div>`,btn('Создать узел','confirm-add','primary'));}
function edgeCategoryFor(from,to){const kinds=Object.fromEntries(state.model.nodes.map(n=>[n.id,n.kind]));return kinds[from]==='source'?'supply':kinds[to]==='customer'?'handoff':'assembly';}
function edgeEditorDialog(index=null,initialFrom=null,initialTo=null){
 const editing=index!==null,edge=editing?state.model.edges[index]:null;
 const selectedFrom=initialFrom??edge?.from??state.model.nodes.find(n=>n.kind==='source')?.id;
 const selectedTo=initialTo??edge?.to??state.model.nodes.find(n=>n.kind==='operation')?.id;
 const starts=state.model.nodes.filter(n=>n.kind!=='customer').map(n=>`<option value="${esc(n.id)}" ${n.id===selectedFrom?'selected':''}>${esc(n.id+' · '+n.name)}</option>`).join('');
 const ends=state.model.nodes.filter(n=>n.kind!=='source').map(n=>`<option value="${esc(n.id)}" ${n.id===selectedTo?'selected':''}>${esc(n.id+' · '+n.name)}</option>`).join('');
 const verification=edge?edgeVerification(edge):'pending_expert_confirmation';
 const statuses=[['documented_control','Подтверждена'],['requires_expert_confirmation','Гипотеза'],['pending_expert_confirmation','Ожидает подтверждения']].map(([v,label])=>`<option value="${v}" ${v===verification?'selected':''}>${label}</option>`).join('');
 showModal(editing?'Изменить материальную связь':'Добавить материальную связь',`<p class="desc">Стрелка задаёт направление движения материала. Проверка сервера не сохранит цикл, запрещённое соединение или разрыв пути до заказчика.</p><div class="field" style="margin-top:15px"><label>Откуда</label><select id="edge-from">${starts}</select></div><div class="field" style="margin-top:12px"><label>Куда</label><select id="edge-to">${ends}</select></div><div class="field" style="margin-top:12px"><label>Статус связи</label><select id="edge-verification">${statuses}</select></div><div class="field" style="margin-top:12px"><label>Основание подтверждения</label><textarea rows="2" id="edge-verification-note" maxlength="1000" placeholder="Укажите проверенное наблюдение или решение эксперта">${esc(edge?.verification_note||'')}</textarea></div><p class="card-sub" style="margin-top:10px">Несколько материальных входов в одну операцию допускаются. Информационные сигналы задаются отдельно. Для подтверждённой связи нужно указать проверенное основание.</p>`,btn(editing?'Сохранить связь':'Добавить связь',editing?'confirm-edit-edge':'confirm-edge','primary',editing?`data-edge-index="${index}"`:''));
}
function deleteSelectedEdgeDialog(){const e=state.model.edges[state.selectedEdgeIndex];if(!e)return;showModal('Удалить материальную связь',`<p class="desc">Удаление связи ${esc(e.from)} → ${esc(e.to)} изменит технологический граф. Сервер проверит, что после удаления все операции остаются на пути от склада до заказчика.</p>`,btn('Удалить связь','confirm-delete-selected-edge','danger'));}
async function loadProject(projectId,persistCurrent=true){
 if(persistCurrent&&state.dbReady&&state.projectId!==projectId&&!await saveWorkspace())throw new Error('Не удалось сохранить текущий проект. Переключение отменено.');
 const saved=await api(`workspace?project_id=${encodeURIComponent(projectId)}`),meta=state.projects.find(p=>p.id===projectId);
 state.projectId=projectId;state.projectName=meta?.name||saved.project_name||saved.model.name;state.projectProduct=meta?.product||saved.project_product||saved.model.product||'';
 rememberProject(projectId);state.baseline=clone(saved.baseline);state.scenarioCatalog=makeScenarioCatalog(state.baseline,saved.model,saved.scenario_catalog||{});state.activeScenario=state.scenarioCatalog.active;state.model=clone(state.scenarioCatalog.scenarios[state.activeScenario]||saved.model);state.tools=normalizeTools(saved.tools||{});state.initial=clone(saved.baseline);state.selected=state.model.nodes.find(n=>n.kind==='operation')?.id;state.selectedEdgeIndex=null;state.undoStack=[];state.redoStack=[];state.pendingEdgeFrom=null;state.dashboardStage=saved.dashboard_stage==='target'?'target':'current';state.showStage=state.dashboardStage;state.dbReady=true;
 state.comparison=await api('compare',{baseline:state.baseline,scenario:state.model});state.baselineResult=state.comparison.baseline;state.result=state.comparison.scenario;
 if(persistCurrent){state.view='overview';render();toast('Открыт проект: '+state.projectName);}
}
async function refreshProjects(){const catalog=await api('projects');state.projects=catalog.projects||[];return state.projects;}
function renderScenarioReport(data){
 const scenarioRows=Object.entries(data.scenarios).map(([id,x])=>`<h2>${esc(scenarioTitle(id))}</h2><p>Изменения: ${x.changes.map(c=>`${esc(c.parameter)} ${num(c.before)} → ${num(c.after)}`).join('; ')||'нет'}</p><table><tr><th>Показатель</th><th>Результат</th><th>Изменение от текущего</th></tr>${[['Модельные передачи','presented','шт.'],['Производительность','throughput_units_hour','шт./ч'],['Модельное НЗП','modelled_wip_units','комплектов'],['Среднее модельное время','avg_flow_s','с']].map(([n,k,u])=>`<tr><td>${n}</td><td>${num(x.result[k])} ${u}</td><td>${num(x.deltas[k])} ${u}</td></tr>`).join('')}</table><p>Узкое место: ${esc(x.bottleneck_before||'—')} → ${esc(x.bottleneck_after||'—')}${x.bottleneck_migrated?' · правило MIG-001':''}</p>`).join('');
 const recRows=(data.recommendations||[]).map(r=>`<li><b>${esc(r.recommendation_id)} · ${esc(r.title)}.</b><p>Почему: ${esc(r.why)}</p><p>Проблема: ${esc(r.problem)}</p><p>Параметры: ${r.parameters?.map(p=>`${esc(p.name)} ${num(p.before)} → ${p.target===null||p.target===undefined?'целевое значение не задано':num(p.target)} (${esc(p.note||'')})`).join('; ')||'Изменять параметры пока не предлагается.'}</p><p>Возможное влияние на KPI: ${esc((r.expected_kpis||[]).join(', '))}</p><p>Риски: ${esc((r.risks||[]).join('; '))}</p><p>Проверка: ${esc(r.verification)}</p><p>Связанный сценарий: ${esc(r.scenario_label||'не назначен — сначала собрать дополнительные данные')} · Статус эффекта: ${esc(r.effect_status)}</p></li>`).join('');
 const findingRows=(data.findings||[]).map(f=>`<li><b>${esc(f.rule_id)} · ${esc(f.title)}.</b> ${esc(f.evidence)} Условие: ${esc(f.condition)} Ограничение: ${esc((f.limitations||[]).join(' '))}</li>`).join('');
 const html=`<!doctype html><html lang="ru"><meta charset="utf-8"><title>${esc(data.title)}</title><style>body{font:15px Arial,sans-serif;color:#283235;max-width:900px;margin:36px auto;padding:0 20px;line-height:1.5}h1{font-size:28px}h2{margin-top:32px;border-bottom:1px solid #ccd3de;padding-bottom:8px}h3{margin:18px 0 8px}table{width:100%;border-collapse:collapse}td,th{border:1px solid #ccd3de;padding:9px;text-align:left}.note{background:#f4f6fa;padding:14px;line-height:1.55}li{margin:0 0 16px}p{margin:6px 0}.muted{color:#687579}</style><h1>${esc(data.title)}</h1><p>${esc(state.projectName)} · ${new Date().toLocaleDateString('ru-RU')}</p><p class="muted">Отчёт сформирован локальным расчётным модулем. Сценарный результат не подтверждает производственный эффект.</p><h2>Проблема</h2><p>${esc(data.problem)}</p><h2>Исходное состояние · текущее</h2><p>Норматив операции О8: ${num(state.baseline.nodes.find(n=>n.id==='o8')?.cycle_s)} с; транспортная партия: ${num(state.baseline.settings.transport_batch)}; модельные передачи: ${num(data.baseline.result.presented)} шт.</p>${scenarioRows}<h2>Диагностические основания</h2><ul>${findingRows}</ul><h2>Рекомендации и способ проверки</h2><ul>${recRows}</ul><h2>Ограничения</h2><ul>${data.limitations.map(x=>`<li>${esc(x)}</li>`).join('')}</ul><div class="note"><b>Вывод.</b> ${esc(data.conclusion)}</div></html>`;
 const frame=document.createElement('iframe');frame.id='scenario-report-frame';frame.title='Предварительный просмотр отчёта';frame.style.cssText='position:fixed;width:1px;height:1px;left:-10000px;top:-10000px;border:0';document.querySelector('#scenario-report-frame')?.remove();frame.srcdoc=html;document.body.appendChild(frame);showModal('Отчёт готов к печати',`<p class="desc">Отчёт включает AS-IS, сравнение сценариев, изменённые параметры, KPI, объяснимые рекомендации, способы проверки и ограничения.</p><p><b>Проблема:</b> ${esc(data.problem)}</p><p><b>Вариантов в отчёте:</b> ${Object.keys(data.scenarios).length}</p><p class="tiny muted">В системном окне печати выберите «Сохранить как PDF».</p>`,btn('Печать / Сохранить в PDF','print-report','primary'));
}
async function loadWhich(endpoint){try{const data=await api(endpoint);state.model=clone(data);state.baseline=clone(data);state.baselineResult=null;state.comparison=null;state.selected=data.nodes.find(n=>n.kind==='operation')?.id;await run(true);state.baselineResult=clone(state.result);render();toast('Модель открыта: '+data.name);}catch(e){toast(e.message);}}
document.addEventListener('click',async e=>{
 const stateChoice=e.target.closest('[data-state-choice]');
 if(stateChoice){
  const value=stateChoice.dataset.stateChoice,context=stateChoice.dataset.stateContext;
  if(stateChoice.disabled)return;
  if(context==='map'){
   state.showStage=value;
   if(value==='current'||value==='target'){
    state.dashboardStage=value;
    if(!state.demoMode&&!await saveWorkspace())toast('Состояние отображается, но выбранный экран не удалось сохранить.');
   }
   render();return;
  }
  if(context==='dashboard'){
   state.dashboardStage=value==='target'?'target':'current';state.showStage=state.dashboardStage;
   await refreshExpertAnalysis();render();
   if(!state.demoMode&&!await saveWorkspace())toast('Состояние отображается, но выбранный экран не удалось сохранить.');
   return;
  }
 }
 const view=e.target.closest('[data-view]');if(view){if(!allowedTabs().some(t=>t[0]===view.dataset.view)){toast('Недостаточно прав доступа');return;}state.view=view.dataset.view;try{if(state.view==='users'){state.adminUsers=(await api('admin/users')).users||[];state.adminAreas=(await api('admin/areas')).areas||[];}if(state.view==='audit'){state.auditEntries=(await api('admin/audit')).entries||[];}if(state.view==='assistant'){await loadAssistantWorkspace(true);}}catch(err){toast(err.message);state.view='overview';}render();return;}
 const edge=e.target.closest('[data-edge-index]');if(edge){state.selectedEdgeIndex=Number(edge.dataset.edgeIndex);state.pendingEdgeFrom=null;render();return;}
 const deleteCause=e.target.closest('[data-fishbone-delete]');if(deleteCause){const c=deleteCause.dataset.fishboneDelete,i=Number(deleteCause.dataset.fishboneIndex);state.tools.fishbone[c].splice(i,1);saveToolInputs();render();return;}
 const sel=e.target.closest('[data-node]');if(sel){
  if(Date.now()<skipClickUntil&&sel.dataset.node===skipClickNode)return;
  const id=sel.dataset.node;
  if(state.view==='map'&&state.showStage==='target'&&state.mapMode==='edges'){
   if(!state.pendingEdgeFrom){state.pendingEdgeFrom=id;state.selected=id;render();toast('Начальный узел выбран. Теперь выберите конечный узел.');return;}
   if(state.pendingEdgeFrom===id){toast('Выберите другой конечный узел.');return;}
   const from=state.pendingEdgeFrom;state.pendingEdgeFrom=null;edgeEditorDialog(null,from,id);return;
  }
  state.selected=id;render();return;
 }
 const floor=e.target.closest('[data-select-node]');if(floor){state.selected=floor.dataset.selectNode;state.view='map';render();return;}
 const kpi=e.target.closest('[data-kpi]');if(kpi){try{const m=state.dashboardStage==='current'?state.baseline:state.model,r=state.dashboardStage==='current'?state.baselineResult:state.result,p=await api('kpi-passport',{model:m,result:r,key:kpi.dataset.kpi});showModal('Паспорт показателя: '+esc(p.name),`<p><b>Значение:</b> ${p.value===null?'Недостаточно данных':num(p.value)} ${esc(p.unit)}</p><p><b>Тип:</b> ${esc(p.value_type)}</p><p><b>Формула:</b> ${esc(p.formula)}</p><p><b>Источник:</b> ${esc(p.source)}</p><p><b>Исходные данные:</b> ${Object.entries(p.inputs).map(([k,v])=>`${esc(k)} ${v===null||v===undefined?'нет данных':(typeof v==='number'?num(v):esc(v))}`).join('; ')}</p><h3>Промежуточные вычисления</h3>${(p.intermediate_steps||[]).map(x=>`<p>${esc(x.label)}: <b>${x.value===null||x.value===undefined?'нет данных':(typeof x.value==='number'?num(x.value):esc(x.value))} ${esc(x.unit||'')}</b></p>`).join('')||'<p>Промежуточные шаги не предоставлены моделью.</p>'}<p><b>Доступность:</b> ${p.availability==='available'?'рассчитано': 'недостаточно данных'}</p><p><b>Ограничения:</b> ${esc(p.limitations)}</p>`, '');}catch(err){toast(err.message);}return;}
 const demoStart=e.target.closest('[data-action="demo-preview-start"]');if(demoStart){try{await api('demo-preview/start',{role:$('#demo-profile-role').value});await init();}catch(err){toast(err.message);}return;}
 const demoStop=e.target.closest('[data-action="demo-preview-stop"]');if(demoStop){try{await api('demo-preview/stop',{});await init();}catch(err){toast(err.message);}return;}
 const adminEdit=e.target.closest('[data-admin-edit]');if(adminEdit){const u=state.adminUsers.find(x=>x.id===Number(adminEdit.dataset.adminEdit));if(!u)return;showModal('Изменить пользователя',`<form id="edit-user-form"><input type="hidden" name="user_id" value="${u.id}"><div class="field"><label>ФИО</label><input name="full_name" value="${esc(u.full_name)}" required></div><div class="field"><label>Почта</label><input name="email" value="${esc(u.email||'')}"></div><div class="field"><label>Роль</label><select name="role">${Object.entries({admin:'Администратор',manager:'Руководитель фабрики',analyst:'Аналитик',worker:'Работник производства',observer:'Наблюдатель'}).map(([k,v])=>`<option value="${k}" ${u.role===k?'selected':''}>${v}</option>`).join('')}</select></div><div class="field"><label>Участок</label><input name="production_area" value="${esc(u.production_area||'')}"></div><button class="btn primary" type="submit">Сохранить</button></form>`);$('#edit-user-form').onsubmit=async ev=>{ev.preventDefault();try{await api('admin/users/update',Object.fromEntries(new FormData(ev.target).entries()));state.adminUsers=(await api('admin/users')).users||[];$('#dialog')?.remove();render();toast('Данные пользователя обновлены');}catch(err){toast(err.message);}};return;}
 const adminBlock=e.target.closest('[data-admin-block]');if(adminBlock){try{await api('admin/users/block',{user_id:Number(adminBlock.dataset.adminBlock),blocked:adminBlock.dataset.blocked==='1'});state.adminUsers=(await api('admin/users')).users||[];render();toast('Статус учётной записи обновлён');}catch(err){toast(err.message);}return;}
 const adminReset=e.target.closest('[data-admin-reset]');if(adminReset){const uid=Number(adminReset.dataset.adminReset);showModal('Сброс пароля',`<p class="desc">Установите временный пароль. Пользователь обязан сменить его при следующем входе. Администратор не получает доступ к постоянному паролю.</p><form id="reset-user-password"><input type="hidden" name="user_id" value="${uid}"><div class="field"><label>Временный пароль</label><input name="temporary_password" type="password" minlength="12" required></div><button class="btn primary" type="submit">Сбросить пароль</button></form>`);$('#reset-user-password').onsubmit=async ev=>{ev.preventDefault();try{await api('admin/users/reset-password',Object.fromEntries(new FormData(ev.target).entries()));$('#dialog')?.remove();toast('Временный пароль установлен. Передайте его пользователю защищённым способом.');}catch(err){toast(err.message);}};return;}
 const assistantChat=e.target.closest('[data-assistant-chat]');if(assistantChat){try{await openAssistantConversation(assistantChat.dataset.assistantChat);render();}catch(err){toast(err.message);}return;}
 const assistantExample=e.target.closest('[data-assistant-example]');if(assistantExample){const input=$('#assistant-message');if(input){input.value=assistantExample.dataset.assistantExample;input.focus();}return;}
 const action=e.target.closest('[data-action]')?.dataset.action;if(!action)return;
 try{switch(action){
  case 'assistant-refresh-status':{const button=e.target.closest('[data-action="assistant-refresh-status"]');if(button){button.disabled=true;button.textContent='Проверяем…';}try{state.assistantStatus=await api('assistant/status');state.assistantError='';}finally{render();}break;}
  case 'assistant-new':await createAssistantConversation();render();break;
  case 'assistant-delete':{if(!state.assistantConversationId)break;await api('assistant/conversations/delete',{conversation_id:state.assistantConversationId});state.assistantConversationId=null;await loadAssistantWorkspace(true);render();break;}
  case 'assistant-retry':await sendAssistantMessage(state.assistantLastQuestion,true);break;
  case 'run':await run();render();break;
  case 'compare':await compareScenario();break;
  case 'analyze-all':{state.multiScenario=await api('scenarios',{baseline:state.baseline,scenarios:state.scenarioCatalog.scenarios});render();toast('Все сохранённые сценарии пересчитаны от одного AS-IS');break;}
  case 'run-sensitivity':{const parameter=$('#sensitivity-parameter').value,start=Number($('#sensitivity-start').value),end=Number($('#sensitivity-end').value),steps=Number($('#sensitivity-steps').value),operation_id=$('#sensitivity-operation').value;state.sensitivity=await api('sensitivity',{model:state.baseline,parameter,start,end,steps,operation_id});render();break;}
  case 'refresh-analysis':{await refreshExpertAnalysis();render();break;}
  case 'apply-recommendation':{const rid=e.target.closest('[data-recommendation-id]')?.dataset.recommendationId;const rec=state.analysis?.recommendations?.find(x=>x.recommendation_id===rid);if(!rec)throw new Error('Рекомендация больше не доступна. Обновите анализ.');if(!rec.scenario_id)throw new Error('Для этой рекомендации сначала нужны фактические измерения; сценарий автоматически не создаётся.');await selectScenario(rec.scenario_id);state.view='scenarios';render();break;}
  case 'open-recommendation':{const rid=e.target.closest('[data-recommendation-id]')?.dataset.recommendationId;const rec=state.analysis?.recommendations?.find(x=>x.recommendation_id===rid);if(!rec)throw new Error('Рекомендация больше не доступна.');const finding=state.analysis?.findings?.find(f=>(rec.rule_ids||[]).includes(f.rule_id)&&f.operation_id);if(finding)state.selected=finding.operation_id;state.view='map';state.showStage=state.dashboardStage;render();break;}
  case 'demo-start':await startDemo();break;
  case 'demo-exit':await exitDemo();break;
  case 'demo-prev':await setDemoStep(state.demoStep-1);break;
  case 'demo-next':if(state.demoStep===DEMO_STEPS.length-1){const data=await api('scenario-report',{baseline:state.baseline,scenarios:state.scenarioCatalog.scenarios,problem:state.tools.problem?.description||''});renderScenarioReport(data);}else await setDemoStep(state.demoStep+1);break;
  case 'link-finding':{const title=e.target.closest('[data-finding-title]')?.dataset.findingTitle||'Проверить операцию',id=e.target.closest('[data-operation-id]')?.dataset.operationId;state.tools.problem={...(state.tools.problem||{}),description:title,operation_id:id||''};state.view='diagnostics';await saveToolInputs();render();break;}
  case 'scenario-report':{const data=await api('scenario-report',{baseline:state.baseline,scenarios:state.scenarioCatalog.scenarios,problem:state.tools.problem?.description||''});renderScenarioReport(data);break;}
  case 'print-report':document.querySelector('#scenario-report-frame')?.contentWindow?.print();break;
  case 'live-transition':if(await compareScenario()){state.showStage='target';state.dashboardStage='target';state.view='map';render();toast('Целевой сценарий показан в этой же сессии.');}break;
  case 'goto-map':state.view='map';render();break;
  case 'goto-target':state.view='map';state.showStage='target';render();break;
  case 'map-mode-move':state.mapMode='move';state.pendingEdgeFrom=null;render();break;
  case 'map-mode-edges':state.mapMode='edges';state.pendingEdgeFrom=null;render();break;
  case 'undo':await restoreHistory(state.undoStack,state.redoStack,'Изменение отменено');break;
  case 'redo':await restoreHistory(state.redoStack,state.undoStack,'Изменение повторено');break;
  case 'edit-selected-edge':if(state.selectedEdgeIndex==null)throw new Error('Сначала выберите стрелку на карте');else edgeEditorDialog(state.selectedEdgeIndex);break;
  case 'delete-selected-edge':deleteSelectedEdgeDialog();break;
  case 'goto-scenarios':state.view='scenarios';render();break;
  case 'goto-parameters':state.view='parameters';render();break;
    case 'diagnostics':state.view='diagnostics';render();break;
  case 'add-fishbone-cause':{const c=e.target.closest('[data-category]')?.dataset.category;if(!FISHBONE_CATEGORIES.includes(c))throw new Error('Неизвестная группа причин');state.tools.fishbone[c].push({text:'',status:'unverified',evidence:''});saveToolInputs();render();document.querySelector(`[data-fishbone-category="${c}"][data-fishbone-field="text"]:last-of-type`)?.focus();break;}
  case 'save-current':toast(await saveWorkspace()?'Проект и его состояния сохранены':'Не удалось сохранить проект');break;
  case 'save-target':await saveTargetScenario();break;
  case 'save-tools':toast(await saveWorkspace()?'Разбор сохранён в базе проекта':'Не удалось сохранить разбор');break;
  case 'create-project':{
   const name=$('#project-name')?.value.trim(),product=$('#project-product')?.value.trim()||'';if(!name)throw new Error('Укажите название проекта');
   if(!await saveWorkspace())throw new Error('Не удалось сохранить текущий проект. Создание отменено.');const result=await api('projects/create',{name,product});await refreshProjects();await loadProject(result.project.id,false);state.view='overview';render();toast('Создан проект: '+name);break;
  }
  case 'open-project':{const id=e.target.closest('[data-project-id]')?.dataset.projectId;if(!id)throw new Error('Не указан проект');await loadProject(id);break;}
  case 'duplicate-project':{
   const id=e.target.closest('[data-project-id]')?.dataset.projectId,p=state.projects.find(x=>x.id===id);if(!p)throw new Error('Проект не найден');
   showModal('Дублировать проект',`<p class="desc">Создастся независимая копия модели «${esc(p.name)}», включая оба состояния и записи разбора.</p><div class="field" style="margin-top:14px"><label for="duplicate-project-name">Название копии</label><input id="duplicate-project-name" maxlength="160" value="${esc(p.name+' — копия')}"></div>`,btn('Создать копию','confirm-duplicate-project','primary',`data-project-id="${esc(id)}"`));break;
  }
  case 'confirm-duplicate-project':{
   const source=e.target.closest('[data-project-id]')?.dataset.projectId,name=$('#duplicate-project-name')?.value.trim();if(!name)throw new Error('Укажите название копии');
   if(!await saveWorkspace())throw new Error('Не удалось сохранить текущий проект. Копирование отменено.');const result=await api('projects/duplicate',{project_id:source,name});$('#dialog')?.remove();await refreshProjects();await loadProject(result.project.id,false);state.view='overview';render();toast('Создана независимая копия: '+name);break;
  }
  case 'delete-project':{
   const id=e.target.closest('[data-project-id]')?.dataset.projectId,p=state.projects.find(x=>x.id===id);if(!p||id==='venio-c')throw new Error('Этот проект удалить нельзя');
   showModal('Удалить проект',`<p class="desc">Будут удалены модель, состояния и разбор проекта «${esc(p.name)}». Действие нельзя отменить.</p>`,btn('Удалить проект','confirm-delete-project','danger',`data-project-id="${esc(id)}"`));break;
  }
  case 'confirm-delete-project':{
   const id=e.target.closest('[data-project-id]')?.dataset.projectId;await api('projects/delete',{project_id:id});$('#dialog')?.remove();await refreshProjects();
   if(id===state.projectId){const fallback=state.projects.find(p=>p.id==='venio-c')||state.projects[0];await loadProject(fallback.id,false);state.view='projects';}
   render();toast('Проект удалён');break;
  }
  case 'export-project':{
   const id=e.target.closest('[data-project-id]')?.dataset.projectId;if(!id)throw new Error('Проект не найден');
   const saved=id===state.projectId?(await saveWorkspace(),workspacePayload()):await api(`workspace?project_id=${encodeURIComponent(id)}`);
   exportFile(`${id}_project.json`,saved);toast('Проект экспортирован');break;
  }
  case 'confirm-import-project':{
   const pending=state.pendingImport;if(!pending)throw new Error('Файл для импорта не выбран');
   const name=$('#import-project-name')?.value.trim(),product=$('#import-project-product')?.value.trim()||'';if(!name)throw new Error('Укажите название проекта');
   if(!await saveWorkspace())throw new Error('Не удалось сохранить текущий проект. Импорт отменён.');const result=await api('projects/import',{model:pending.model,baseline:pending.baseline,tools:pending.tools,name,product});state.pendingImport=null;$('#dialog')?.remove();await refreshProjects();await loadProject(result.project.id,false);state.view='overview';render();toast('Импортирован новый проект: '+name);break;
  }
  case 'assistant-focus':case 'assistant-open':state.view='assistant';await loadAssistantWorkspace(true);render();setTimeout(()=>$('#assistant-message')?.focus(),20);break;
  case 'generic':await loadWhich('generic');break;
  case 'original':await loadWhich('demo');break;
  case 'export':exportFile((state.model.id||'process')+'_model.json',state.model);break;
  case 'import':$('#import-file').click();break;
  case 'logout':await api('logout',{});state.model=null;state.user=null;state.csrfToken=null;renderLogin();break;
  case 'change-password':renderPasswordChange(false);break;
  case 'reset':{const baseline=clone(state.baseline);await applyModelChange(m=>{for(const key of Object.keys(m))delete m[key];Object.assign(m,baseline);},'Целевой сценарий сброшен к исходному');await compareScenario();break;}
  case 'preset-batch-one':await selectScenario('batch_one');break;
  case 'preset-bottleneck':{if(isVenio(state.baseline)){await selectScenario('operation8_120');break;}const node=state.model.nodes.filter(n=>n.kind==='operation').sort((a,b)=>b.cycle_s-a.cycle_s)[0];if(node){const id=node.id;await applyModelChange(m=>{const n=m.nodes.find(n=>n.id===id);n.cycle_s=Math.max(1,Math.round(n.cycle_s*0.8));n.cycle_basis='target_hypothesis_not_fact';},'Отдельная гипотеза применена');state.selected=id;await compareScenario();}break;}
  case 'recalculate-target':if(await run(true)){toast('Целевой сценарий пересчитан.');render();}break;
  case 'edit-target':state.view='parameters';state.showStage='target';render();break;
  case 'add-operation':addOperationDialog();break;
  case 'add-edge':edgeEditorDialog();break;
  case 'reset-layout':await applyModelChange(m=>{delete m.kpsc_layout;},'Авторасположение восстановлено');break;
  case 'close-dialog':$('#dialog')?.remove();break;
  case 'confirm-delete-selected-edge':{
   const index=state.selectedEdgeIndex;if(index==null||!state.model.edges[index])throw new Error('Выберите материальную связь');
   await applyModelChange(m=>{m.edges.splice(index,1);},'Материальная связь удалена');state.selectedEdgeIndex=null;
   $('#dialog')?.remove();render();break;
  }
  case 'confirm-add':{
   const name=$('#new-name')?.value.trim();const cycle=Number($('#new-cycle')?.value);const idx=Number($('#new-parent')?.value);
   if(!name||!(cycle>0&&cycle<=7200))throw new Error('Укажите название и цикл от 1 до 7200 секунд');
   const old=state.model.edges[idx];if(!old)throw new Error('Неверная связь');
   let j=1;while(state.model.nodes.some(n=>n.id==='custom'+j))j++;
   const id='custom'+j;
   await applyModelChange(m=>{
    m.nodes.push({id,kind:'operation',name,cycle_s:cycle,workers:1,defect_pct:0,evidence:'Введено вручную, проверить',cycle_basis:'hypothesis'});
    m.edges.splice(idx,1,{from:old.from,to:id,category:'assembly',verification:'requires_expert_confirmation'},{from:id,to:old.to,category:'assembly',verification:'requires_expert_confirmation'});
   },'Операция создана как гипотеза');
   $('#dialog')?.remove();state.selected=id;render();break;
  }
  case 'confirm-edge':{
   const from=$('#edge-from').value,to=$('#edge-to').value,verification=$('#edge-verification').value,verification_note=$('#edge-verification-note').value.trim();
   if(verification==='documented_control'&&(!verification_note||/гипотез|предполож|требует сверки/i.test(verification_note)))throw new Error('Для подтверждённой связи укажите проверенное основание');
   const existed=state.model.edges.some(edge=>edge.from===from&&edge.to===to);
   if(existed)throw new Error('Связь уже существует');
   await applyModelChange(m=>{m.edges.push({from,to,category:edgeCategoryFor(from,to),verification,verification_note});},'Материальная связь добавлена');state.selectedEdgeIndex=state.model.edges.length-1;$('#dialog')?.remove();render();break;
  }
  case 'confirm-edit-edge':{
   const index=Number(e.target.closest('[data-edge-index]')?.dataset.edgeIndex),from=$('#edge-from').value,to=$('#edge-to').value,verification=$('#edge-verification').value,verification_note=$('#edge-verification-note').value.trim();
   if(verification==='documented_control'&&(!verification_note||/гипотез|предполож|требует сверки/i.test(verification_note)))throw new Error('Для подтверждённой связи укажите проверенное основание');
   if(!Number.isInteger(index)||!state.model.edges[index])throw new Error('Выбранная связь больше недоступна');
   const duplicate=state.model.edges.some((edge,i)=>i!==index&&edge.from===from&&edge.to===to);if(duplicate)throw new Error('Такая связь уже существует');
   await applyModelChange(m=>{Object.assign(m.edges[index],{from,to,category:edgeCategoryFor(from,to),verification,verification_note});},'Материальная связь изменена');state.selectedEdgeIndex=index;$('#dialog')?.remove();render();break;
  }
 }}catch(err){toast(err.message);}
});
document.addEventListener('submit',async e=>{if(e.target.id==='assistant-message-form'){e.preventDefault();const question=$('#assistant-message')?.value||'';await sendAssistantMessage(question,false);return;}if(e.target.id!=='create-user-form')return;e.preventDefault();try{await api('admin/users/create',Object.fromEntries(new FormData(e.target).entries()));state.adminUsers=(await api('admin/users')).users||[];toast('Пользователь создан. Временный пароль необходимо передать ему защищённым способом.');render();}catch(err){toast(err.message);}});
document.addEventListener('input',e=>{
 const t=e.target;
 if(t.id==='assistant-message'){t.style.height='auto';t.style.height=Math.min(t.scrollHeight,180)+'px';return;}
 if(state.demoMode&&(t.dataset.tool||t.dataset.fishboneField)){toast('Редактирование выключено в демонстрационном режиме.');return;}
 if(t.dataset.tool){if(t.dataset.tool.startsWith('actuals.'))return;assignToolInput(t.dataset.tool,t.value);if(t.dataset.tool.startsWith('why.'))syncWhyPrompts();saveToolInputs();return;}
 if(t.dataset.fishboneField){updateFishboneField(t);saveToolInputs();}
});
document.addEventListener('change',async e=>{
 const t=e.target;
 if(t.id==='assistant-message'){t.style.height='auto';t.style.height=Math.min(t.scrollHeight,180)+'px';return;}
 if(state.demoMode&&(t.dataset.tool||t.dataset.setting||t.dataset.nodeField||t.dataset.fishboneField)){toast('Редактирование выключено в демонстрационном режиме.');render();return;}
 if(t.id==='scenario-choice'){await selectScenario(t.value);return;}
 if(t.dataset.tool){const [group,key]=t.dataset.tool.split('.');if(group==='actuals'){
  const raw=t.value.trim(),value=raw===''?null:Number(raw),previous=state.tools.actuals?.[key]??null;
  if(value!==null&&(!Number.isInteger(value)||value<0||value>10000)){toast('Фактические данные: укажите целое число от 0 до 10000');t.value=previous??'';return;}
  const actuals=state.tools.actuals||{},presented=key==='presented_units'?value:actuals.presented_units;
  if(presented!==null&&presented!==undefined){for(const [field,label] of [['accepted_units','принятое'],['rejected_units','отклонённое']]){const count=key===field?value:actuals[field];if(count!==null&&count!==undefined&&count>presented){toast(`Фактически ${label} не может превышать фактически предъявленное количество`);t.value=previous??'';return;}}}const accepted=key==='accepted_units'?value:actuals.accepted_units,rejected=key==='rejected_units'?value:actuals.rejected_units;if(accepted!==null&&accepted!==undefined&&rejected!==null&&rejected!==undefined&&accepted+rejected>presented){toast('Сумма принятого и отклонённого не может превышать предъявленное количество');t.value=previous??'';return;}
  state.tools.actuals[key]=value;saveToolInputs();render();return;
 }else{assignToolInput(t.dataset.tool,t.value);if(group==='why')syncWhyPrompts();saveToolInputs();return;}}
 if(t.dataset.fishboneField){updateFishboneField(t,true);saveToolInputs();return;}
 if(t.dataset.setting){
  const key=t.dataset.setting,raw=t.value.trim(),v=raw===''?null:Number(raw);
  if(v!==null&&!Number.isFinite(v)){toast('Некорректное значение');render();return;}
  try{await applyModelChange(m=>{m.settings[key]=v;if(key==='shift_s'||key==='target_units')m.settings.takt_s=m.settings.shift_s/m.settings.target_units;},'Параметр обновлён');}
  catch(err){toast('Не сохранено: '+err.message);render();}
  return;
 }
 if(t.dataset.settingsSelect){
  try{await applyModelChange(m=>{m.settings[t.dataset.settingsSelect]=t.value;},'Правило перевозки обновлено');}
  catch(err){toast('Не сохранено: '+err.message);render();}
  return;
 }
 if(t.dataset.nodeField){
  const id=t.dataset.nodeId,key=t.dataset.nodeField,v=Number(t.value);
  if(t.value.trim()===''||!Number.isFinite(v)||v<=0||(key==='workers'&&!Number.isInteger(v))){toast('Введите допустимое положительное значение');render();return;}
  try{await applyModelChange(m=>{const node=m.nodes.find(x=>x.id===id);if(!node)throw Error('Узел не найден');node[key]=v;if(node.cycle_basis==='work_standard_not_observed')node.cycle_basis='changed_as_scenario';},'Параметр операции сохранён');}
  catch(err){toast('Не сохранено: '+err.message);render();}
  return;
 }
 if(t.id==='import-file'){
  const file=t.files[0];if(!file)return;if(file.size>1024*1024){toast('Максимальный размер: 1 МБ');t.value='';return;}
  try{
   const document=JSON.parse(await file.text()),model=document.model||document,baseline=document.baseline||model;
   await api('validate',model);await api('validate',baseline);
   state.pendingImport={model,baseline,tools:document.tools||null};
   const suggestedName=document.project_name||model.name||file.name.replace(/\.json$/i,'');
   showModal('Предварительный просмотр импорта',`<p class="desc">Проверена модель версии ${esc(model.schema_version)}. Найдено узлов: ${model.nodes.length}; материальных связей: ${model.edges.length}. После подтверждения импорт сохранится как новый проект.</p><div class="field" style="margin-top:14px"><label for="import-project-name">Название проекта</label><input id="import-project-name" maxlength="160" value="${esc(suggestedName)}"></div><div class="field" style="margin-top:12px"><label for="import-project-product">Выпускаемая продукция</label><input id="import-project-product" maxlength="160" value="${esc(document.project_product||model.product||'')}"></div><p class="tiny muted" style="margin-top:12px">Импортируемые данные не заменят VENIO-C или другие проекты.</p>`,btn('Импортировать как новый проект','confirm-import-project','primary'));
  }catch(err){toast('Ошибка предварительной проверки: '+err.message);state.pendingImport=null;}finally{t.value='';}
 }
});
window.addEventListener('keydown',e=>{
 if(e.target?.id==='assistant-message'&&e.key==='Enter'&&!e.shiftKey){e.preventDefault();e.target.form?.requestSubmit();return;}
 if(e.key==='Escape'){$('#dialog')?.remove();return;}
 if(state.demoMode||state.showStage!=='target'||state.mapMode!=='move')return;
 const group=e.target.closest?.('#flow-space svg [data-node]');
 if(!group||!['ArrowLeft','ArrowRight','ArrowUp','ArrowDown'].includes(e.key))return;
 e.preventDefault();const id=group.dataset.node;
 const before=clone(state.model),pos=graphGeometry(state.model).positions[id];if(!pos)return;
 const step=e.shiftKey?30:12;
 const dx=e.key==='ArrowRight'?step:e.key==='ArrowLeft'?-step:0;
 const dy=e.key==='ArrowDown'?step:e.key==='ArrowUp'?-step:0;
 (state.model.kpsc_layout||(state.model.kpsc_layout={}))[id]={x:Math.max(15,pos.x+dx),y:Math.max(72,pos.y+dy)};
 state.undoStack.push(before);if(state.undoStack.length>50)state.undoStack.shift();state.redoStack=[];state.selected=id;state.dashboardStage='target';updateWorkingScenario(state.model);state.comparison=null;redrawMapOnly();[...document.querySelectorAll('#flow-space [data-node]')].find(n=>n.dataset.node===id)?.focus();saveWorkspace();
});
(async()=>{try{await init();}catch(e){renderLogin('Не удалось подключиться к системе. Проверьте запуск сервера.');}})();
