"""Объяснимая диагностика и поддержка принятия решений на основе локальной модели процесса.

Все рекомендации являются проверяемыми гипотезами модели. Они не заявляют
о наблюдаемом производственном эффекте и не подменяют отсутствующие измерения вымышленными данными.
"""
from __future__ import annotations
import copy
import re
from .engine import simulate
from .model import validate, ModelError

KPI_PASSPORTS = {
    'presented': ('Передано заказчику по модели', 'шт.', 'Сумма событий передачи заказчику в событийной модели за смену', 'Расчётное', 'Не равно фактическому предъявлению или приёмке.'),
    'finished': ('Завершено на ОТК по модели', 'шт.', 'Сумма завершений операции ОТК за смену, включая модельное внутреннее списание', 'Расчётное', 'Не означает решение заказчика.'),
    'throughput_units_hour': ('Производительность модельной передачи', 'шт./ч', 'Передано заказчику по модели / (длительность смены, с / 3600)', 'Расчётное', 'Зависит от событийной модели и параметров.'),
    'modelled_wip_units': ('Модельное НЗП', 'комплектов', 'Количество уникальных номеров комплектов в незавершённом потоке на конец смены', 'Расчётное', 'Не измеренный фактический запас.'),
    'avg_flow_s': ('Среднее модельное время до передачи', 'с', 'Среднее по изделиям: время модельной передачи − время запуска', 'Расчётное', 'Не фактическое ВПП; ожидания могут быть упрощены.'),
    'theoretical_critical_path_s': ('Критический путь без ожиданий', 'с', 'Сумма нормативных длительностей операций на критическом пути', 'Расчётное', 'Не включает фактические ожидания и измеренные перевозки.'),
    'scrap_simulated': ('Модельное внутреннее списание', 'шт.', 'Количество событий внутреннего списания по заданным долям дефектности', 'Сценарное', 'Не фактический брак; при отсутствии подтверждённых долей результат не является наблюдением.'),
    'not_transferred': ('Не передано заказчику к концу смены', 'шт.', 'max(0, запущено в модель − передано заказчику по модели)', 'Расчётное', 'Не число отказов заказчика.'),
    'bottleneck_cycle_s': ('Цикл потенциального ограничения', 'с/ед.', 'Цикл выбранной операции; ранжирование: цикл / число исполнителей', 'Нормативное', 'Ранжирование по параметрам модели; не подтверждённое узкое место производства.'),
}

# Стабильные идентификаторы правил позволяют интерфейсу, рекомендациям и документации
# ссылаться на одно диагностическое условие без необходимости анализировать его текст.
RULE_CATALOG = {
    'BOT-001': {
        'name': 'Наибольший расчётный цикл на исполнителя',
        'condition': 'max(cycle_s / workers) among production operations',
        'indicators': ['cycle_s', 'workers', 'takt_s', 'utilization_pct'],
        'priority': 'high',
        'limitations': ['Ранжирование параметров модели, а не доказанное узкое место площадки.'],
    },
    'TAKT-001': {
        'name': 'Превышение такта',
        'condition': 'cycle_s / workers > takt_s',
        'indicators': ['cycle_s', 'workers', 'takt_s'],
        'priority': 'high',
        'limitations': ['Цикл должен быть подтверждён наблюдением; норматив нельзя автоматически считать фактом.'],
    },
    'LOAD-001': {
        'name': 'Неравномерность расчётной нагрузки',
        'condition': 'max(cycle_s / workers) / min(cycle_s / workers) >= 1.5',
        'indicators': ['cycle_s', 'workers'],
        'priority': 'medium',
        'limitations': ['Сравниваются только операции, присутствующие в текущей модели.'],
    },
    'QUEUE-001': {
        'name': 'Модельное накопление очереди',
        'condition': 'queue_max_tokens > 0',
        'indicators': ['queue_max_tokens'],
        'priority': 'medium',
        'limitations': ['Очередь — результат симуляции; фактическое ожидание на рабочем месте не измерено.'],
    },
    'WIP-001': {
        'name': 'Незавершённое производство на конец смены',
        'condition': 'modelled_wip_units > 0',
        'indicators': ['modelled_wip_units', 'released', 'presented'],
        'priority': 'medium',
        'limitations': ['Модельное НЗП не является фактическим подсчётом складских и межоперационных запасов.'],
    },
    'TRANS-001': {
        'name': 'Сценарные параметры транспортировки',
        'condition': 'trips_simulated > 0 and/or travel_s > 0',
        'indicators': ['trips_simulated', 'tokens_moved', 'transport_batch', 'travel_s'],
        'priority': 'medium',
        'limitations': ['Глобальные параметры не описывают отдельные маршруты, возврат, загрузку и ожидание запроса.'],
    },
    'DATA-001': {
        'name': 'Недостаточность фактических измерений',
        'condition': 'one or more operation cycles are not observed measurements',
        'indicators': ['cycle_basis', 'evidence'],
        'priority': 'info',
        'limitations': ['Без замеров нельзя подтверждать производственные причины и эффект мероприятий.'],
    },
    'MIG-001': {
        'name': 'Миграция ранжированного ограничения',
        'condition': 'baseline bottleneck id differs from scenario bottleneck id',
        'indicators': ['bottleneck_before', 'bottleneck_after'],
        'priority': 'medium',
        'limitations': ['Перемещение выявлено сравнением двух расчётных моделей, а не обследованием участка.'],
    },
}


def bottleneck(result):
    ops = [x for x in result.get('operations', []) if x.get('id') != 'qc']
    return max(ops, key=lambda x: x['cycle_s'] / x['workers'], default=None)


def _finding(rule_id, *, title, status, operation_id='', evidence='', suggestion='',
             indicators=None, applicability='', priority=None):
    rule = RULE_CATALOG[rule_id]
    return {
        'finding_id': f"{rule_id}:{operation_id or 'process'}",
        'rule_id': rule_id,
        'rule_name': rule['name'],
        'condition': rule['condition'],
        'priority': priority or rule['priority'],
        'level': {'high': 'Высокий', 'medium': 'Средний', 'info': 'Информационный'}[priority or rule['priority']],
        'status': status,
        'operation_id': operation_id,
        'title': title,
        'evidence': evidence,
        'indicators': indicators or {},
        'suggestion': suggestion,
        'applicability': applicability or 'Применимость ограничена составом и допущениями текущей модели.',
        'limitations': list(rule['limitations']),
        'tools': ['5 почему', 'Диаграмма Исикавы', '8D'],
    }


def findings(model, result):
    """Возвращает результаты диагностики по правилам с явными метаданными правил и подтверждающими данными."""
    s = model['settings']
    ops = [x for x in result.get('operations', []) if x.get('id') != 'qc']
    rows = []
    ordered = sorted(ops, key=lambda x: x['cycle_s'] / x['workers'], reverse=True)
    current = ordered[0] if ordered else None

    if current:
        load = current['cycle_s'] / current['workers']
        rows.append(_finding(
            'BOT-001', title='Наибольший норматив на одного исполнителя',
            status='Потенциальное ограничение', operation_id=current['id'],
            evidence=(f"{current['name']}: {load:g} с/ед. на исполнителя; такт "
                      f"{s['takt_s']:g} с/ед.; загрузка модели {current.get('utilization_pct', 0):g}% ."),
            indicators={'cycle_s': current['cycle_s'], 'workers': current['workers'],
                        'cycle_per_worker_s': round(load, 3), 'takt_s': s['takt_s'],
                        'utilization_pct': current.get('utilization_pct')},
            suggestion='Подтвердить цикл и очередь наблюдением; не выбирать мероприятие только по ранжированию модели.',
            applicability='Операции ранжируются по cycle_s / workers; ОТК исключена из сравнения производственных операций.'
        ))

    for op in ops:
        unit = op['cycle_s'] / op['workers']
        if unit > s['takt_s']:
            rows.append(_finding(
                'TAKT-001', title=op['name'] + ' превышает такт',
                status='Требует замера', operation_id=op['id'],
                evidence=f"Цикл {op['cycle_s']:g} с / {op['workers']} исп. = {unit:g} с/ед.; такт {s['takt_s']:g} с/ед.; превышение {unit-s['takt_s']:g} с.",
                indicators={'cycle_s': op['cycle_s'], 'workers': op['workers'],
                            'cycle_per_worker_s': round(unit, 3), 'takt_s': s['takt_s'],
                            'excess_s': round(unit - s['takt_s'], 3)},
                suggestion='Снять повторные замеры цикла и ожиданий; проверить метод работы, доступность инструмента и распределение задач. После этого проверить гипотезу в сценарии.',
                applicability='Правило применяется к операциям, имеющим положительный цикл и число исполнителей.'
            ))

    if len(ordered) > 1:
        hi, lo = ordered[0], ordered[-1]
        hi_load = hi['cycle_s'] / hi['workers']
        lo_load = lo['cycle_s'] / lo['workers']
        ratio = hi_load / lo_load if lo_load > 0 else None
        if ratio is not None and ratio >= 1.5:
            rows.append(_finding(
                'LOAD-001', title='Различается расчётная нагрузка операций',
                status='Гипотеза', operation_id=hi['id'],
                evidence=f"{hi['name']}: {hi_load:g} с/ед.; {lo['name']}: {lo_load:g} с/ед.; отношение {ratio:.2f}.",
                indicators={'slow_operation_id': hi['id'], 'fast_operation_id': lo['id'],
                            'slow_cycle_per_worker_s': round(hi_load, 3),
                            'fast_cycle_per_worker_s': round(lo_load, 3), 'ratio': round(ratio, 3)},
                suggestion='Сопоставить хронометраж, очереди и содержание работ обоих участков; затем оценить балансировку как отдельную гипотезу.',
                applicability='Порог 1.5 — эвристика диагностики модели, а не норматив предприятия.'
            ))

    for op in ops:
        queue = op.get('queue_max_tokens', 0)
        if queue > 0:
            rows.append(_finding(
                'QUEUE-001', title=f"{op['name']}: модельная очередь",
                status='Расчётное наблюдение', operation_id=op['id'],
                evidence=f"Максимум очереди по расчёту: {queue} комплектов.",
                indicators={'queue_max_tokens': queue},
                suggestion='Проверить наличие очереди на рабочем месте, посчитать её фактическую длину и длительность ожидания в нескольких контрольных интервалах.',
                applicability='Очередь считается внутри событийной модели и зависит от заданного горизонта смены.'
            ))

    wip = result.get('modelled_wip_units')
    if isinstance(wip, (int, float)) and wip > 0:
        rows.append(_finding(
            'WIP-001', title='На конец смены в модели остаются незавершённые комплекты',
            status='Расчётное наблюдение',
            evidence=f"Модельное НЗП: {wip} комплектов; запущено: {result.get('released', 0)}, передано по модели: {result.get('presented', 0)}.",
            indicators={'modelled_wip_units': wip, 'released': result.get('released'), 'presented': result.get('presented')},
            suggestion='Сверить состав незавершённого потока с фактическим подсчётом по операциям; отдельно измерить ожидание и перемещения.',
            applicability='Модель считает уникальные комплекты конечных изделий, а не отдельные компоненты.'
        ))

    transport_data = result.get('transport', {})
    trips = transport_data.get('trips_simulated', 0)
    travel = s.get('travel_s', 0)
    if trips > 0 or travel > 0:
        rows.append(_finding(
            'TRANS-001', title='Транспортировка задана глобальными параметрами модели',
            status='Сценарное наблюдение',
            evidence=f"Модельные рейсы: {trips}; перемещённые токены: {transport_data.get('tokens_moved', 0)}; партия: {s.get('transport_batch', '—')} шт.; время рейса: {travel:g} с.",
            indicators={'trips_simulated': trips, 'tokens_moved': transport_data.get('tokens_moved', 0),
                        'transport_batch': s.get('transport_batch'), 'travel_s': travel},
            suggestion='Снять маршруты, время движения, погрузки/выгрузки и ожидания запроса. Сравнить транспортную партию отдельным сценарием только после фиксации базового режима.',
            applicability='Один размер партии и одно время рейса применяются ко всем материальным связям; отдельные маршруты не моделируются.'
        ))

    unmeasured = [n for n in model.get('nodes', [])
                  if n.get('kind') == 'operation' and n.get('cycle_basis') != 'observed_measurement']
    if unmeasured:
        rows.append(_finding(
            'DATA-001', title='Циклы операций не подтверждены фактическим хронометражом',
            status='Недостаточно фактических данных',
            evidence=f"Операций без статуса фактического замера: {len(unmeasured)} из {len([n for n in model.get('nodes', []) if n.get('kind') == 'operation'])}.",
            indicators={'unmeasured_operation_ids': [n['id'] for n in unmeasured]},
            suggestion='Собрать повторные замеры рабочего цикла, ожиданий, числа исполнителей и разброса по нескольким изделиям. Не интерпретировать норматив как фактический результат.',
            applicability='Поле cycle_basis должно явно иметь значение observed_measurement, чтобы считаться наблюдаемым замером.'
        ))

    if not rows:
        rows.append(_finding(
            'DATA-001', title='Недостаточно данных для подтверждения отсутствия проблем',
            status='Недостаточно данных',
            evidence='Введённые параметры не выявили диагностируемых признаков. Это не доказывает отсутствие проблем на производстве.',
            suggestion='Собрать фактические циклы, ожидания, запасы и транспортные данные; повторить анализ.',
            indicators={},
            applicability='Правила работают только по показателям, которые присутствуют в модели и расчёте.'
        ))
    return rows


def recommendations(model, result, findings_rows=None, baseline=None, scenarios=None):
    """Формирует карточки рекомендаций, связанные с подтверждающими данными и сценариями.

    Связь устанавливается только с известными и независимыми кандидатами сценариев.
    Остальные пункты остаются рекомендациями по сбору данных, а не вымышленными
    эффектами сценариев.
    """
    rows = findings_rows if findings_rows is not None else findings(model, result)
    baseline = baseline or model
    scenario_models = scenarios if isinstance(scenarios, dict) else {}
    recs = []
    seen = set()

    takt_findings = [f for f in rows if f['rule_id'] == 'TAKT-001']
    bottleneck_op = bottleneck(result)
    if takt_findings:
        o8 = next((n for n in baseline.get('nodes', []) if n.get('id') == 'o8'), None)
        candidate = None
        if (baseline.get('id') == 'venio-c' and o8 and o8.get('cycle_s', 0) > baseline['settings']['takt_s']
                and 'operation8_120' in scenario_models):
            candidate = 'operation8_120'
        recs.append({
            'recommendation_id': 'REC-TAKT-01', 'title': 'Проверить гипотезу снижения цикла операции',
            'why': 'Экспертное правило TAKT-001 обнаружило превышение такта на одной или нескольких операциях.',
            'problem': '; '.join(f['title'] for f in takt_findings[:3]),
            'rule_ids': ['TAKT-001'],
            'parameters': [{'name': f"Цикл · {f['operation_id']}", 'before': f['indicators']['cycle_s'],
                            'target': baseline['settings']['takt_s'] if f['operation_id'] == 'o8' else None,
                            'note': 'Целевое значение является проверяемой гипотезой, не подтверждённым нормативом.'}
                           for f in takt_findings[:3]],
            'expected_kpis': ['загрузка операции', 'модельная передача за смену', 'модельное НЗП', 'ранжированное ограничение'],
            'risks': ['Сокращение цикла может быть недостижимо без изменения метода, оснастки или распределения работы.',
                      'Слишком раннее изменение норматива может маскировать потери и ухудшить качество данных.'],
            'verification': 'Сначала провести повторный хронометраж и разбор состава операции; затем пересчитать один фактор отдельно и сравнить с тем же AS-IS.',
            'scenario_id': candidate, 'scenario_label': 'H-02 · отдельная гипотеза операции 8' if candidate else None,
            'effect_status': 'Не подтверждён; проверяется симуляцией и замером на участке.'
        })
        seen.add('TAKT-001')

    if (baseline.get('id') == 'venio-c' and baseline.get('settings', {}).get('transport_batch', 2) > 1
            and 'batch_one' in scenario_models):
        recs.append({
            'recommendation_id': 'REC-TRANS-01', 'title': 'Сравнить альтернативный размер транспортной партии',
            'why': 'В модели задан глобальный размер транспортной партии; H-01 уже существует как независимая гипотеза и не меняет цикл операций.',
            'problem': 'Влияние партии на очереди и модельный выпуск зависит от допущений транспортного алгоритма.',
            'rule_ids': ['TRANS-001'],
            'parameters': [{'name': 'Транспортная партия', 'before': baseline['settings']['transport_batch'], 'target': 1,
                            'note': 'H-01 изменяет только партию; цикл операции 8 остаётся неизменным.'}],
            'expected_kpis': ['модельные рейсы', 'перемещённые токены', 'модельная передача за смену', 'модельное НЗП'],
            'risks': ['В модели время рейса равно заданному значению и используется глобально.',
                      'При нулевом времени рейса результат чувствителен к порядку событий и не доказывает производственный эффект.'],
            'verification': 'Открыть H-01, пересчитать относительно того же AS-IS; перед реальным решением снять фактические маршруты, время и ожидание транспортировки.',
            'scenario_id': 'batch_one', 'scenario_label': 'H-01 · транспортная партия 2 → 1',
            'effect_status': 'Сценарный эффект; не подтверждён производственными измерениями.'
        })
        seen.add('TRANS-001')

    if any(f['rule_id'] in {'QUEUE-001', 'WIP-001', 'LOAD-001', 'DATA-001'} for f in rows):
        recs.append({
            'recommendation_id': 'REC-DATA-01', 'title': 'Подтвердить поток хронометражем и учётом НЗП',
            'why': 'Модельные очереди, НЗП, дисбаланс и нормативы не доказывают, что такие же потери существуют на площадке.',
            'problem': 'Недостаточно наблюдаемых данных, чтобы установить коренную причину и выбрать мероприятие.',
            'rule_ids': sorted({f['rule_id'] for f in rows if f['rule_id'] in {'QUEUE-001', 'WIP-001', 'LOAD-001', 'DATA-001'}}),
            'parameters': [],
            'expected_kpis': ['фактический цикл операции', 'фактическое ожидание', 'фактическое НЗП', 'длительность и маршрут перевозки'],
            'risks': ['Без одинаковой методики измерений сравнение смен и участков будет некорректным.'],
            'verification': 'Зафиксировать несколько повторов цикла, очереди на временных отметках, НЗП по комплектам и параметры маршрута; внести подтверждённые значения в отдельный пользовательский сценарий.',
            'scenario_id': None, 'scenario_label': None,
            'effect_status': 'KPI не прогнозируются до появления фактических исходных данных.'
        })

    if not recs:
        recs.append({
            'recommendation_id': 'REC-DATA-BASELINE', 'title': 'Сохранить базис и проверить полноту исходных данных',
            'why': 'Правила не выявили обоснованного сценария для автоматического перехода.',
            'problem': 'Недостаточно оснований для выбора изменения параметров.', 'rule_ids': ['DATA-001'],
            'parameters': [], 'expected_kpis': ['полнота фактических замеров'],
            'risks': ['Изменение неподтверждённых параметров может исказить выводы.'],
            'verification': 'Проверьте источники циклов, ресурсов, транспортировки и НЗП; после подтверждения запустите диагностику повторно.',
            'scenario_id': None, 'scenario_label': None,
            'effect_status': 'Прогноз не строится: данных для обоснованного сценария недостаточно.'
        })
    return recs


def decision_support(model, result=None, baseline=None, scenarios=None):
    validate(model)
    calculated = simulate(model)  # Формируйте доказательства на основе текущей модели, а не данных, переданных клиентом.
    rows = findings(model, calculated)
    recs = recommendations(model, calculated, rows, baseline=baseline, scenarios=scenarios)
    migration = None
    if baseline is not None:
        validate(baseline)
        old = bottleneck(simulate(baseline))
        new = bottleneck(calculated)
        if old and new and old['id'] != new['id']:
            migration = _finding(
                'MIG-001', title='После изменения параметров ранжированное ограничение переместилось',
                status='Изменение сценария', operation_id=new['id'],
                evidence=f"До: {old['name']} ({old['cycle_s']/old['workers']:g} с/ед.); после: {new['name']} ({new['cycle_s']/new['workers']:g} с/ед.).",
                indicators={'bottleneck_before': old['id'], 'bottleneck_after': new['id']},
                suggestion='Не останавливать анализ на прежней операции: проверить новый участок и повторно пройтись по очередям и циклам.',
                applicability='Сравнение двух детерминированных расчётов, не фактическое перемещение узкого места.'
            )
            rows.insert(0, migration)
            recs.append({
                'recommendation_id': 'REC-MIG-01', 'title': 'Проверить участок, который стал новым ограничением',
                'why': 'Правило MIG-001 выявило смену операции с максимальным cycle_s / workers.',
                'problem': migration['evidence'], 'rule_ids': ['MIG-001'],
                'parameters': [], 'expected_kpis': ['цикл новой операции', 'очередь новой операции', 'загрузка новой операции'],
                'risks': ['Ранжирование может измениться из-за нормативных, а не измеренных времён.'],
                'verification': 'Снять фактический цикл и очередь нового участка после изменения параметров и сравнить на одинаковом горизонте смены.',
                'scenario_id': None, 'scenario_label': None,
                'effect_status': 'Перемещение подтверждено только внутри модели.'
            })
    return {'findings': rows, 'recommendations': recs, 'rules': RULE_CATALOG,
            'scenario_context': {'model_id': model.get('id'), 'bottleneck_id': (bottleneck(calculated) or {}).get('id')},
            'limitations': ['Диагностика работает по правилам и данным модели, а не по нейросети.',
                            'Нормативные циклы не заменяют фактический хронометраж.',
                            'Сценарный результат не является подтверждённым производственным эффектом.']}


def answer_question(question, model, baseline=None, scenarios=None, actuals=None):
    """Небольшой явный классификатор намерений; неподдерживаемые вопросы допускаются к дальнейшей обработке."""
    if not isinstance(question, str) or not question.strip():
        return {'recognized': False, 'intent': None,
                'answer': 'Введите вопрос о текущей модели, операциях, такте, сценариях, KPI или данных для измерения.'}
    validate(model)
    result = simulate(model)
    q = re.sub(r'\s+', ' ', question.lower()).strip()
    ops = [x for x in result.get('operations', []) if x.get('id') != 'qc']
    top = bottleneck(result)
    takt = model['settings']['takt_s']
    ctx = model.get('name', 'выбранная модель')
    actuals = actuals if isinstance(actuals, dict) else {}

    def reply(intent, text):
        return {'recognized': True, 'intent': intent, 'answer': text,
                'context': {'model_name': ctx, 'model_id': model.get('id'),
                            'bottleneck_id': top.get('id') if top else None,
                            'takt_s': takt}}

    if any(k in q for k in ('какие данные', 'что измер', 'что собрать', 'каких данных', 'не хватает')):
        return reply('data_requirements',
            'Для более точного анализа нужны: повторные фактические циклы каждой операции; число одновременно работающих исполнителей; начало/окончание ожидания и длина очереди; НЗП по комплектам на фиксированные моменты; маршрут, расстояние, время движения и погрузки/выгрузки логиста; фактический выпуск и данные ОТК. '
            'В проекте сейчас нет подтверждённого фактического хронометража, поэтому нормативы не заменяют эти измерения.')

    if ('мигр' in q or 'перемест' in q) and ('узк' in q or 'огранич' in q):
        base = baseline or model
        validate(base)
        old = bottleneck(simulate(base))
        new = bottleneck(result)
        if old and new and old['id'] != new['id']:
            return reply('bottleneck_migration',
                f"В базовом состоянии максимум cycle_s / workers был у «{old['name']}»: {old['cycle_s']/old['workers']:g} с/ед. В выбранном сценарии он у «{new['name']}»: {new['cycle_s']/new['workers']:g} с/ед. Это миграция ранжирования внутри модели. Проверьте фактический цикл и очередь обоих участков; прежняя операция может оставаться проблемной даже после перехода.")
        if old and new:
            return reply('bottleneck_migration',
                f"По текущим расчётам ранжированная операция не изменилась: «{new['name']}» ({new['cycle_s']/new['workers']:g} с/ед.). Сравниваемые состояния не показывают миграцию ограничения.")

    if ('сценар' in q or 'вариант' in q) and any(k in q for k in ('время цикла', 'цикл операции', 'цикл лучше')):
        base = baseline or model
        validate(base)
        candidates = [('AS-IS', base)]
        if model != base:
            candidates.append(('Выбранный сценарий', model))
        catalog = scenarios if isinstance(scenarios, dict) else {}
        for scenario_id, candidate in catalog.items():
            if isinstance(candidate, dict) and candidate not in [item[1] for item in candidates]:
                validate(candidate)
                candidates.append((str(scenario_id), candidate))
        ranked_cycles = []
        for label, candidate in candidates:
            measured = bottleneck(simulate(candidate))
            if measured:
                ranked_cycles.append((label, measured['cycle_s'] / measured['workers'], measured['name']))
        if not ranked_cycles:
            return reply('scenario_cycle_comparison', 'В доступных сценариях нет производственных операций для сравнения времени цикла.')
        ranked_cycles.sort(key=lambda item: item[1])
        lines = [f"{label}: максимум cycle_s / workers = {value:g} с/ед. (операция «{operation}»)"
                 for label, value, operation in ranked_cycles]
        return reply('scenario_cycle_comparison',
            'Сценарии ранжированы по меньшему максимальному cycle_s / workers — прокси оценки цикла ограничивающей операции в этой модели. ' +
            '; '.join(lines) + '. Это не среднее фактическое время протекания и не подтверждённый производственный эффект.')

    if any(k in q for k in ('лучший сценарий', 'какой сценарий', 'сценарий лучше', 'лучше по')):
        base = baseline or model
        validate(base)
        catalog = scenarios if isinstance(scenarios, dict) else {}
        usable = {str(k): v for k, v in catalog.items() if isinstance(v, dict) and v != base}
        if not usable:
            return reply('scenario_comparison', 'В контексте нет готовых альтернативных сценариев для сравнения. Откройте лабораторию сценариев и рассчитайте H-01, H-02 и пользовательские варианты.')
        compared = compare_many(base, usable)
        ranked = sorted(compared['scenarios'].items(),
                        key=lambda kv: (kv[1]['result'].get('presented', 0),
                                        -kv[1]['result'].get('modelled_wip_units', 0)), reverse=True)
        lines = [f"{name}: {item['result'].get('presented', '—')} модельных передач; НЗП {item['result'].get('modelled_wip_units', '—')}; изменение ограничения: {'да' if item.get('bottleneck_migrated') else 'нет'}"
                 for name, item in ranked]
        return reply('scenario_comparison',
            'Сравнение ниже ранжировано только по количеству модельных передач за смену; при равенстве выше сценарий с меньшим модельным НЗП. '
            + '; '.join(lines) + '. Это не универсальный «лучший» сценарий и не доказательство эффекта на производстве.')

    if any(k in q for k in ('парт', 'логист', 'перевоз', 'транспорт')):
        batch = model['settings'].get('transport_batch')
        travel = model['settings'].get('travel_s', 0)
        transport = result.get('transport', {})
        if 'измен' in q or 'если' in q or 'что будет' in q:
            base = baseline or model
            alt = copy.deepcopy(base)
            if alt['settings'].get('transport_batch', 1) == 2:
                alt['settings']['transport_batch'] = 1
                label = 'проверочный вариант с партией 1 вместо 2'
            else:
                return reply('transport_scenario',
                    f"В выбранной модели партия равна {batch} шт., время рейса — {travel:g} с. Для количественного прогноза укажите конкретный новый размер партии в параметрах и пересчитайте пользовательский сценарий; система не будет угадывать целевое значение.")
            diff = compare_many(base, {label: alt})['scenarios'][label]
            r = diff['result']; d = diff['deltas']
            return reply('transport_scenario',
                f"Проверена отдельная гипотеза: партия 2 → 1, остальные параметры взяты из базового состояния. Модельная передача: {simulate(base)['presented']} → {r['presented']} шт. (Δ {d['presented']:+g}); модельное НЗП: {simulate(base)['modelled_wip_units']} → {r['modelled_wip_units']} (Δ {d['modelled_wip_units']:+g}). Рейсы: {r['transport']['trips_simulated']}. Время рейса в модели {alt['settings'].get('travel_s', 0):g} с. Это результат абстракции текущего симулятора, не подтверждённый производственный эффект.")
        return reply('transport_parameters',
            f"В выбранной модели транспортная партия — {batch} шт.; глобальное время рейса — {travel:g} с; рассчитано рейсов: {transport.get('trips_simulated', 0)}; перемещено токенов: {transport.get('tokens_moved', 0)}. Разные маршруты и фактическое время логиста не заданы.")

    if any(k in q for k in ('такт', 'не уклады', 'превыш')):
        over = [o for o in ops if o['cycle_s'] / o['workers'] > takt]
        if not over:
            return reply('takt_compliance', f"По текущим параметрам ни одна производственная операция не превышает такт {takt:g} с/ед. Это вывод по модели, а не подтверждение соблюдения такта на площадке.")
        details = '; '.join(f"{o['name']}: {o['cycle_s']:g} с / {o['workers']} исп. = {o['cycle_s']/o['workers']:g} с/ед. (на {o['cycle_s']/o['workers']-takt:g} с выше такта)" for o in over)
        return reply('takt_exceedance', f"Такт выбранной модели — {takt:g} с/ед. Превышают его: {details}. Времена следует подтвердить повторным хронометражом.")

    if any(k in q for k in ('критич', 'проблем', 'приоритет')):
        diag = findings(model, result)
        top_rows = [f"{f['priority'].upper()} · {f['rule_id']} · {f['title']}: {f['evidence']}" for f in diag[:6]]
        return reply('critical_findings', 'По выбранной модели экспертные правила выявили: ' + '; '.join(top_rows)
                     + '. Статусы отражают модельные признаки; фактическая причина требует свидетельств.')

    if any(k in q for k in ('узк', 'бутыл', 'огранич')):
        if not top:
            return reply('bottleneck', 'В модели нет операций, по которым можно ранжировать ограничение.')
        unit = top['cycle_s'] / top['workers']
        op_row = next((o for o in ops if o['id'] == top['id']), {})
        gap = unit - takt
        relation = f"выше такта на {gap:g} с/ед." if gap > 0 else f"не превышает такт (запас {abs(gap):g} с/ед.)"
        return reply('bottleneck',
            f"В выбранной модели максимальное значение cycle_s / workers у операции «{top['name']}» (ID {top['id']}): цикл {top['cycle_s']:g} с, исполнителей {top['workers']}, расчётная нагрузка {unit:g} с/ед., такт {takt:g} с/ед. Она {relation}. Загрузка модели — {op_row.get('utilization_pct', 'нет данных')}%; максимальная очередь — {op_row.get('queue_max_tokens', 'нет данных')}. Это ранжированное потенциальное ограничение, а не подтверждённая причина на производстве.")

    if any(k in q for k in ('выпуск', 'план', 'факт', 'отклон')):
        planned = model['settings']['target_units']
        presented = result.get('presented')
        if actuals.get('presented_units') is not None:
            fact_text = f" Фактически предъявлено заказчику {actuals.get('presented_units')} шт.; принято {actuals.get('accepted_units') if actuals.get('accepted_units') is not None else 'нет данных'}; отклонено {actuals.get('rejected_units') if actuals.get('rejected_units') is not None else 'нет данных'}."
        else:
            fact_text = ' Фактические предъявление, приёмка и отказы не внесены.'
        return reply('plan_and_output',
            f"План выбранной модели — {planned} шт.; запущено — {result.get('released')} шт.; передано заказчику по модели — {presented} шт.; отклонение модельной передачи от плана — {presented-planned:+} шт. Это расчёт, не фактическая приёмка.{fact_text}")

    if any(k in q for k in ('впп', 'время протек')):
        value = result.get('avg_flow_s')
        if value is None:
            return reply('flow_time', 'В выбранной модели нет завершённых передач, по которым можно вычислить среднее время. Фактическое ВПП не измерено; нужно фиксировать момент входа изделия в поток, момент выхода и ожидания.')
        return reply('flow_time',
            f"Среднее модельное время до передачи — {value:g} с. Это значение симулятора по завершённым передачам; оно не является фактическим ВПП. Фактическое ВПП требует отметок времени входа и выхода изделия и учёта ожиданий.")

    return {'recognized': False, 'intent': None,
            'answer': 'Я не распознала вопрос в рамках текущей локальной базы правил. Поддерживаются вопросы о такте, узком месте, очередях/НЗП, транспортной партии, сравнении сценариев, изменении ограничения, KPI и необходимых измерениях. Вопрос не будет заменён догадкой.',
            'context': {'model_name': ctx, 'model_id': model.get('id'), 'bottleneck_id': top.get('id') if top else None}}


def compare_many(baseline, scenarios):
    validate(baseline)
    if not isinstance(scenarios, dict) or not 1 <= len(scenarios) <= 8:
        raise ModelError('Для сравнения нужно от 1 до 8 сценариев')
    base = simulate(baseline)
    outputs = {}
    for name, model in scenarios.items():
        validate(model)
        result = simulate(model)
        changed = []
        bs, ts = baseline['settings'], model['settings']
        for key, label in [('transport_batch', 'Транспортная партия'), ('travel_s', 'Время рейса'), ('logists', 'Логисты')]:
            if bs.get(key) != ts.get(key):
                changed.append({'parameter': label, 'before': bs.get(key), 'after': ts.get(key)})
        bn = {n['id']: n for n in baseline['nodes']}; tn = {n['id']: n for n in model['nodes']}
        for node_id in bn.keys() & tn.keys():
            for key, label in [('cycle_s', 'Цикл операции'), ('workers', 'Исполнители')]:
                if bn[node_id].get(key) != tn[node_id].get(key):
                    changed.append({'parameter': label + ' · ' + tn[node_id]['name'], 'before': bn[node_id].get(key), 'after': tn[node_id].get(key)})
        old, new = bottleneck(base), bottleneck(result)
        migrated = bool(old and new and old['id'] != new['id'])
        outputs[name] = {
            'result': result, 'changes': changed,
            'bottleneck_before': old['name'] if old else None,
            'bottleneck_after': new['name'] if new else None,
            'bottleneck_before_id': old['id'] if old else None,
            'bottleneck_after_id': new['id'] if new else None,
            'bottleneck_migrated': migrated,
            'migration_rule_id': 'MIG-001' if migrated else None,
            'deltas': {k: (round(result.get(k) - base.get(k), 2)
                           if isinstance(result.get(k), (int, float)) and isinstance(base.get(k), (int, float)) else None)
                       for k in ('presented', 'throughput_units_hour', 'modelled_wip_units', 'avg_flow_s', 'theoretical_critical_path_s', 'scrap_simulated')}
        }
    return {'baseline': base, 'scenarios': outputs,
            'caveat': 'Сценарные результаты модели; не доказательство эффекта на производстве.'}


def sensitivity(model, parameter, start, end, steps=5, operation_id=None):
    validate(model)
    if isinstance(steps, bool) or not isinstance(steps, int) or not 2 <= steps <= 21:
        raise ModelError('Число точек должно быть от 2 до 21')
    minimum = 0 if parameter == 'travel_s' else 1
    if parameter not in ('transport_batch', 'travel_s', 'logists', 'cycle_s', 'workers'):
        raise ModelError('Параметр не поддерживается')
    if isinstance(start, bool) or isinstance(end, bool) or not isinstance(start, (int, float)) or not isinstance(end, (int, float)) or start < minimum or end < minimum or start > end:
        raise ModelError('Укажите допустимый диапазон до большего значения')
    if parameter in ('transport_batch', 'logists', 'workers') and (not float(start).is_integer() or not float(end).is_integer()):
        raise ModelError('Для целочисленного параметра укажите целые границы диапазона')
    points = []
    for i in range(steps):
        value = start + (end - start) * i / (steps - 1); variant = copy.deepcopy(model)
        if parameter in ('transport_batch', 'travel_s', 'logists'):
            variant['settings'][parameter] = int(round(value)) if parameter in ('transport_batch', 'logists') else value
        elif parameter in ('cycle_s', 'workers'):
            node = next((x for x in variant['nodes'] if x['id'] == operation_id), None)
            if not node or node['kind'] not in ('operation', 'quality'):
                raise ModelError('Выберите операцию для анализа чувствительности')
            node[parameter] = int(round(value)) if parameter == 'workers' else value
            if parameter == 'cycle_s': node['cycle_basis'] = 'target_hypothesis_not_fact'
        result = simulate(variant); b = bottleneck(result)
        points.append({'value': variant['settings'].get(parameter) if parameter in variant['settings'] else next(x[parameter] for x in variant['nodes'] if x['id'] == operation_id),
                       'presented': result['presented'], 'throughput_units_hour': result['throughput_units_hour'],
                       'wip': result['modelled_wip_units'], 'bottleneck': b['name'] if b else None,
                       'bottleneck_id': b['id'] if b else None, 'scrap_simulated': result['scrap_simulated']})
    migrations = []
    for a, b in zip(points, points[1:]):
        if a['bottleneck_id'] != b['bottleneck_id']:
            migrations.append({'from': a['bottleneck'], 'to': b['bottleneck'], 'between': [a['value'], b['value']], 'rule_id': 'MIG-001'})
    return {'parameter': parameter, 'operation_id': operation_id, 'points': points,
            'bottleneck_migrations': migrations,
            'caveat': 'Диапазон задан пользователем и является сценарием. Все точки рассчитаны от одной исходной модели.'}


def kpi_passport(model, result, key):
    if key not in KPI_PASSPORTS:
        raise ModelError('Паспорт для этого показателя не найден')
    title, unit, formula, kind, limits = KPI_PASSPORTS[key]
    source = 'Параметры модели и событийный расчёт backend/engine.py'
    value = result.get(key)
    inputs = {
        'смена, с': model['settings']['shift_s'], 'план, шт.': model['settings']['target_units'],
        'запуск, шт.': model['settings']['release_units'], 'транспортная партия, шт.': model['settings']['transport_batch'],
        'время рейса, с': model['settings'].get('travel_s', 0)
    }
    steps = []
    if key == 'presented':
        steps = [{'label': 'События передачи заказчику в симуляторе', 'value': value, 'unit': unit}]
    elif key == 'finished':
        steps = [{'label': 'Завершения операции ОТК за смену', 'value': value, 'unit': unit}]
    elif key == 'throughput_units_hour':
        hours = model['settings']['shift_s'] / 3600
        steps = [{'label': 'Длительность смены', 'value': hours, 'unit': 'ч'},
                 {'label': 'Модельные передачи', 'value': result.get('presented'), 'unit': 'шт.'},
                 {'label': 'Деление передач на часы смены', 'value': value, 'unit': unit}]
    elif key == 'not_transferred':
        steps = [{'label': 'Запущено в модель', 'value': result.get('released'), 'unit': 'шт.'},
                 {'label': 'Передано по модели', 'value': result.get('presented'), 'unit': 'шт.'},
                 {'label': 'max(0, запуск − передача)', 'value': value, 'unit': unit}]
    elif key == 'modelled_wip_units':
        steps = [{'label': 'Уникальные комплекты в очередях, обработке, перевозке или ожидании передачи на конец смены',
                  'value': value, 'unit': unit}]
    elif key == 'avg_flow_s':
        steps = [{'label': 'Среднее время по завершённым модельным передачам', 'value': value, 'unit': unit},
                 {'label': 'Число модельных передач', 'value': result.get('presented'), 'unit': 'шт.'}]
    elif key == 'theoretical_critical_path_s':
        steps = [{'label': 'Последовательность узлов критического пути', 'value': ' → '.join(result.get('critical_path_nodes', [])), 'unit': ''},
                 {'label': 'Сумма циклов пути без ожиданий', 'value': value, 'unit': unit}]
    elif key == 'scrap_simulated':
        steps = [{'label': 'События внутреннего модельного списания', 'value': value, 'unit': unit}]
        kind = 'Сценарное'
    elif key == 'bottleneck_cycle_s':
        op = next((x for x in result.get('operations', []) if x['id'] == (result.get('potential_bottleneck') or {}).get('id')), None)
        if op:
            value = op['cycle_s']; node = next(n for n in model['nodes'] if n['id'] == op['id'])
            kind = 'Нормативное' if node.get('cycle_basis') == 'work_standard_not_observed' else ('Фактическое измерение' if node.get('cycle_basis') == 'observed_measurement' else 'Сценарное')
            source = 'Параметр операции в модели; provenance: ' + str(node.get('cycle_basis', 'не указан'))
            inputs.update({'операция': op['name'], 'цикл операции, с': op['cycle_s'], 'исполнители, чел.': op['workers'], 'такт, с/ед.': model['settings']['takt_s']})
            steps = [{'label': 'Цикл операции', 'value': op['cycle_s'], 'unit': 'с'},
                     {'label': 'Исполнители', 'value': op['workers'], 'unit': 'чел.'},
                     {'label': 'Нагрузка для ранжирования: цикл / исполнители', 'value': round(op['cycle_s'] / op['workers'], 3), 'unit': 'с/ед.'},
                     {'label': 'Такт', 'value': model['settings']['takt_s'], 'unit': 'с/ед.'}]
    availability = 'available' if value is not None else 'insufficient_data'
    return {'key': key, 'name': title, 'value': value, 'unit': unit, 'formula': formula,
            'source': source, 'value_type': kind, 'inputs': inputs, 'intermediate_steps': steps,
            'availability': availability, 'limitations': limits}


def scenario_report(baseline, scenarios, problem=''):
    data = compare_many(baseline, scenarios)
    baseline_findings = findings(baseline, data['baseline'])
    report_recommendations = recommendations(baseline, data['baseline'], baseline_findings,
                                              baseline=baseline, scenarios=scenarios)
    return {'title': 'Отчёт по анализу производственного сценария',
            'problem': problem or 'Не указана; требуется зафиксировать наблюдаемый симптом.',
            'baseline': {'name': baseline.get('name', 'Исходная модель'), 'model': baseline, 'result': data['baseline']},
            'scenarios': data['scenarios'], 'findings': baseline_findings,
            'recommendations': report_recommendations, 'rules': RULE_CATALOG,
            'limitations': [data['caveat'], 'Нормативы не являются фактическим хронометражом.',
                            'Приёмка и отказы заказчика моделью не рассчитываются.',
                            'Время перевозки и доли дефектности требуют подтверждённых входных данных.'],
            'conclusion': 'Сравните рассчитанные сценарии и подтвердите ключевые входные данные на участке до принятия решения.'}
