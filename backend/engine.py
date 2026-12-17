"""Детерминированная событийная симуляция сборочного графа DAG, соединений AND-join и пакетной транспортировки.

ЯВНЫЕ УПРОЩЕНИЯ:
- Плановые нормативы операций не являются измеренными циклами текущего состояния.
- В демонстрации все необходимые комплекты компонентов доступны в момент t=0; начальное НЗП равно 0.
- Один токен на ребре представляет один комплект/подсборку для одного конечного изделия.
- Маршруты и значения брака являются гипотезами, а не подтверждёнными наблюдениями.
- Время транспортировки по умолчанию равно нулю, поскольку фактическое значение не предоставлено.
- AND-join потребляет по одному входу от каждого предшественника; циклы списания и переделки не моделируются.
"""
from __future__ import annotations
from collections import deque
from itertools import count
import heapq
import random
from .model import validate


def simulate(model):
    g=validate(model); nodes=g['nodes']; s=g['settings']; horizon=s['shift_s'];
    source=g['source']; customer=g['customer']; qc=g['qc']
    pending={ (e['from'],e['to']):deque() for e in g['edges']}
    delivered={edge:deque() for edge in pending}
    for dst in g['outgoing'][source]:
        key=(source,dst)
        for order_id in range(s['release_units']): pending[key].append({'birth':0.0, 'lot':order_id})
    busy={n:0 for n in nodes}; processed={n:0 for n in nodes}; started={n:0 for n in nodes};
    op_busy_s={n:0.0 for n in nodes}; max_queues={n:0 for n in nodes}; waited={n:0.0 for n in nodes};
    events=[]; counter=count(); time=0.; presented=0; finished=0; presented_times=[]; finished_times=[]
    deliveries=0; transported=0; active_logists=0; trip_seconds=0.; ready_for_presentation=deque();
    events_seen=0
    completed_scrap=0
    rand=random.Random(int(s.get('seed',2026)))
    op_ids=[n for n in g['order'] if nodes[n]['kind'] in ('operation','quality')]
    last_queue_counts={n:0 for n in op_ids}

    def push(t, event, **kw): heapq.heappush(events,(round(t,7),next(counter),event,kw))

    def update_queue(n):
        if n not in last_queue_counts:return
        q=sum(len(delivered[(a,n)]) for a in g['incoming'][n])
        max_queues[n]=max(max_queues[n],q)
        last_queue_counts[n]=q

    def plan_transport():
        nonlocal active_logists, deliveries, transported, trip_seconds
        # В режиме точных партий отгрузка возможна только при наличии достаточного количества.
        # Перемещения в производстве и снабжение со склада обрабатываются единообразно.
        batch=s['transport_batch']; exact=s['transport_policy']=='exact'
        while active_logists<s['logists']:
            options=[]
            for key,queue in pending.items():
                if key[1]==customer: continue  # Получение продукции заказчиком, а не логистическое перемещение.
                if queue and (not exact or len(queue)>=batch):
                    options.append((queue[0]['birth'],key[0],key[1],key))
            if not options:break
            options.sort();key=options[0][-1]
            take=min(batch,len(pending[key])); payload=[pending[key].popleft() for _ in range(take)]
            active_logists+=1;deliveries+=1;transported+=take
            dt=s.get('travel_s',0)
            trip_seconds+=min(dt,max(0,horizon-time))
            push(time+max(0,dt),'arrival', edge=key,tokens=payload)

    def start_operations(n):
        if n not in op_ids:return
        needed=[(parent,n) for parent in g['incoming'][n]]
        if not needed: return
        node=nodes[n]
        # AND-join: собирайте компоненты для ОДНОГО И ТОГО ЖЕ идентификатора готового изделия.
        # Обычное извлечение FIFO из каждого входящего ребра может смешать два изделия после брака.
        while busy[n]<node['workers'] and all(delivered[e] for e in needed) and started[n]<s['release_units']:
            common=set(token['lot'] for token in delivered[needed[0]])
            for edge in needed[1:]:
                common.intersection_update(token['lot'] for token in delivered[edge])
            if not common:
                break
            lot=min(common)
            inputs=[]
            for edge in needed:
                match=next(token for token in delivered[edge] if token['lot']==lot)
                delivered[edge].remove(match)
                inputs.append(match)
            birth=min(x['birth'] for x in inputs)
            waited[n]+=sum(time-x.get('delivered_at',time) for x in inputs)/len(inputs)
            busy[n]+=1;started[n]+=1; update_queue(n)
            cycle=node['cycle_s']; op_busy_s[n]+=min(cycle,max(0,horizon-time))
            push(time+cycle,'complete',node=n,birth=birth,lot=lot)

    # Получение продукции заказчиком выполняется с интервалом такта, в том числе в конце смены.
    tick=s['takt_s']
    while tick<=horizon+1e-7:
        push(tick,'pickup');tick+=s['takt_s']
    plan_transport()
    while events:
        # Оставляйте первое будущее событие в очереди, чтобы снимок НЗП на конец смены
        # учитывал работу, которая ещё обрабатывается или находится в пути.
        if events[0][0]>horizon+1e-7:break
        t,_,etype,p=heapq.heappop(events)
        time=t;events_seen+=1
        if events_seen>300000:raise ValueError('Превышен лимит событий')
        if etype=='arrival':
            active_logists-=1
            key=p['edge']
            for token in p['tokens']:
                token['delivered_at']=time
                delivered[key].append(token)
            update_queue(key[1]);start_operations(key[1]);plan_transport()
        elif etype=='complete':
            nid=p['node'];busy[nid]-=1;processed[nid]+=1
            defective=rand.random()*100 < nodes[nid].get('defect_pct',0)
            if nid==qc:
                # finished означает, что операция контроля качества завершена независимо от
                # смоделированного результата. Приёмка продукции заказчиком здесь не моделируется.
                finished+=1;finished_times.append(time)
                if defective:
                    completed_scrap+=1
                else:
                    ready_for_presentation.append({'birth':p['birth'],'done':time,'lot':p['lot']})
            elif defective:
                completed_scrap+=1
            else:
                for target in g['outgoing'][nid]:
                    pending[(nid,target)].append({'birth':p['birth'],'lot':p['lot']})
            start_operations(nid);plan_transport()
        elif etype=='pickup':
            if ready_for_presentation and presented<s['target_units']:
                token=ready_for_presentation.popleft();presented+=1
                presented_times.append({'t':time,'flow_s':time-token['birth'],'lot':token['lot']})
    throughput=presented/(horizon/3600)
    live_lots=set()
    for queue in list(pending.values())+list(delivered.values()): live_lots.update(token['lot'] for token in queue)
    live_lots.update(token['lot'] for token in ready_for_presentation)
    for event in events:
        payload=event[3]
        if event[2]=='complete' and 'lot' in payload:
            live_lots.add(payload['lot'])
        elif event[2]=='arrival':
            live_lots.update(token['lot'] for token in payload.get('tokens',[]))
    bottleneck=max((n for n in op_ids if n!=qc),key=lambda n:nodes[n]['cycle_s']/nodes[n]['workers'])
    by_operation=[]
    for n in op_ids:
        row=nodes[n]
        by_operation.append({
            'id':n,'name':row['name'],'cycle_s':row['cycle_s'],'workers':row['workers'],
            'started':started[n], 'completed':processed[n],
            'capacity_units_hour':round(3600*row['workers']/row['cycle_s'],2),
            'utilization_pct':round(100*op_busy_s[n]/(horizon*row['workers']),1),
            'queue_max_tokens':max_queues[n],
            'risk_above_takt':row['cycle_s']/row['workers']>s['takt_s'],
            'source':row.get('evidence','unknown'),
        })
    max_path={}; predecessor={}
    for n in g['order']:
        inputs=g['incoming'][n]
        prev=max(inputs,key=lambda x:max_path.get(x,0),default=None)
        max_path[n]=max_path.get(prev,0)+(nodes[n].get('cycle_s',0) if nodes[n]['kind'] in {'operation','quality'} else 0)
        predecessor[n]=prev
    critical=[];n=customer
    while n is not None:
        if n not in (source,customer):critical.append(n)
        n=predecessor[n]
    critical.reverse()
    price=s.get('unit_sale_price');raw=s.get('unit_material_cost');labor=s.get('labor_cost_shift');
    logistics=s.get('logistic_cost_shift');overhead=s.get('overhead_cost_shift')
    finance={
        'status':'calculated' if all(x is not None for x in (price,raw,labor,logistics,overhead)) else 'insufficient_data',
        'revenue':round(presented*price,2) if price is not None else None,
        'revenue_basis':'modelled_presentations' if price is not None else None,
        'materials':round(s['release_units']*raw,2) if raw is not None else None,
        'labor':labor,'logistics':logistics,'overhead':overhead,'profit':None,
    }
    if finance['status']=='calculated':
        finance['profit']=round(finance['revenue']-finance['materials']-labor-logistics-overhead,2)
    venio = model.get('id')=='venio-c' and model.get('status')=='illustrative_normative_scenario'
    synthetic = not venio
    return {
        'status':'ok','simulation_type':'deterministic_educational_scenario',
        'shift_s':horizon,'target':s['target_units'],'released':s['release_units'],
        'presented':presented,'finished':finished,'scrap_simulated':completed_scrap,
        'planned_units':s['target_units'],'modelled_transfer_deviation_units':presented-s['target_units'],
        'modelled_wip_units':len(live_lots),'not_transferred':max(0,s['release_units']-presented),
        'customer_acceptance_modelled':False,'customer_rejections_modelled':False,
        'wip_unit_definition':'Модельное НЗП — число уникальных комплектов конечных изделий с незавершённой операцией, в очереди или перевозке, а также ожидающих модельной передачи заказчику на конец смены. Отдельные компоненты внутри комплекта не суммируются; это не измеренный производственный запас.',
        'indicator_definitions':{
            'planned_units':'План на смену из производственной программы модели.',
            'released':'Количество изделий, запущенных в расчётный поток.',
            'finished':'Количество изделий, для которых в модели завершилась операция ОТК; клиентское решение о приёмке не моделируется.',
            'presented':'Количество изделий, переданных заказчику по модельному графику после ОТК; это не фактическая приёмка заказчиком.',
            'not_transferred':'Количество запущенных изделий без модельной передачи к концу смены; сюда могут входить незавершённые и списанные в модели изделия. Это не число отказов заказчика.',
            'modelled_wip_units':'Уникальные комплекты в очередях, обработке, перевозке или ожидающие передачи заказчику на конец смены.'
        },
        'throughput_units_hour':round(throughput,2),
        'avg_flow_s':round(sum(x['flow_s'] for x in presented_times)/presented,1) if presented else None,
        'first_presentation_s':presented_times[0]['t'] if presented else None,
        'presented_lot_ids':[row['lot'] for row in presented_times],
        'theoretical_critical_path_s':round(max_path[customer],1),
        'critical_path_nodes':critical,
        'potential_bottleneck':{'id':bottleneck,'name':nodes[bottleneck]['name'],
                                'cycle_s':nodes[bottleneck]['cycle_s'],'takt_s':s['takt_s']},
        'operations':by_operation,
        'transport':{'trips_simulated':deliveries,'tokens_moved':transported,
                     'seconds_busy_assumed':round(trip_seconds,1), 'assumed_trip_time_s':s.get('travel_s',0),
                     'trip_time_scope':'Один параметр времени применяется к каждому рейсу по материальной связи; отдельные маршруты, загрузка/выгрузка и обратный путь не моделируются.',
                     'measured_route_distance_m':None,
                     'warehouse_supply':{'batch_units':s['transport_batch'],'trip_time_s':s.get('travel_s',0),'dispatch_rule':s['transport_policy']},
                     'inter_operation':{'batch_units':s['transport_batch'],'trip_time_s':s.get('travel_s',0),'dispatch_rule':s['transport_policy']},
                     'batch_scope':'Один глобальный параметр применяется к каждой материальной связи, включая снабжение со склада и межоперационные передачи; передача заказчику перевозкой логиста не считается.',
                     'dispatch_rule_description':'exact ждёт накопления полной партии на каждой связи; max отправляет доступное количество до размера партии. Планирование запускается при инициализации и после прибытия перевозки или завершения операции. Отдельный сигнал запроса и время ожидания до запроса не моделируются.',
                     'zero_time_event_order':'Рейсы с нулевым временем прибытия обрабатываются в порядке добавления событий; планирование перевозок выполняется немедленно после каждого прибытия. Это правило симулятора, не подтверждённая логика логистики фабрики.'},
        'financial':finance,
        'timeline':presented_times,
        'warnings':[
            'Происхождение времён пользовательской/синтетической модели не подтверждено организаторами.' if synthetic else 'Операционные времена — нормативные суммы рабочих стандартов, НЕ фактический хронометраж.',
            'Маршруты пользовательской/синтетической модели требуют отдельного подтверждения.' if synthetic else 'Технологические связи между операциями восстановлены по текстам стандартов и требуют подтверждения экспертами.',
            'Начальные подсборки и НЗП в сценарии не заданы; комплектующие условно доступны в момент запуска.',
            'Нулевое время транспортировки и значения дефектности в модели — технические допущения, НЕ наблюдения на фабрике.'
              if not any(n.get('defect_pct') for n in nodes.values()) and s.get('travel_s')==0 else
              'Параметры транспортировки и брака относятся к сценарию, а не к подтверждённым замерам.',
            'Клиентская приёмка и отказы заказчика не моделируются; число модельных передач не является фактическим качеством.',
            'Результат имитации НЕ равен фактическому ВПП согласно МУ-17-2023: для ВПП нужны наблюдения ожиданий и перевозок.'
        ],
        'data_status':'synthetic_only' if synthetic else 'normative_plus_hypothetical_graph',
    }


def compare(baseline,scenario):
    a=simulate(baseline);b=simulate(scenario)
    keys=['presented','throughput_units_hour','avg_flow_s','not_transferred','theoretical_critical_path_s','modelled_wip_units','modelled_transfer_deviation_units']
    delta={}
    for key in keys:
        x,y=a[key],b[key]
        delta[key]={'before':x,'after':y,'difference':round(y-x,2) if x is not None and y is not None else None}
    return {'baseline':a,'scenario':b,'delta':delta,
            'caveat':'Изменения — сценарный результат модели, не подтверждённый эффект внедрения.'}
