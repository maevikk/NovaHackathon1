"""Регрессионные тесты независимости визуальной раскладки, происхождения данных и соединений AND-join."""
import copy
import json
import unittest
from pathlib import Path
from backend.engine import simulate
from backend.model import validate, ModelError
from backend.server import validate_workspace

DATA=Path(__file__).parents[1]/'data'
BASE=json.loads((DATA/'venio_factory.json').read_text('utf8'))


class EditorInvariantTests(unittest.TestCase):
    def test_drag_coordinates_do_not_change_a_single_simulation_result(self):
        moved=copy.deepcopy(BASE)
        moved['kpsc_layout']={'o1':{'x':300,'y':300},'o8':{'x':1200,'y':600}}
        validate(moved)
        self.assertEqual(simulate(BASE),simulate(moved))
        self.assertEqual(BASE['edges'],moved['edges'])

    def test_reject_unknown_map_node(self):
        m=copy.deepcopy(BASE)
        m['kpsc_layout']={'fake':{'x':300,'y':100}}
        with self.assertRaisesRegex(ModelError,'неизвестный узел'):
            validate(m)

    def test_reject_bad_map_coordinates(self):
        for bad in ('a',-2,float('nan'),float('inf'),10001):
            m=copy.deepcopy(BASE)
            m['kpsc_layout']={'o1':{'x':bad,'y':200}}
            with self.subTest(value=bad),self.assertRaises(ModelError):validate(m)

    def test_takt_is_derived_from_shift_and_demand(self):
        m=copy.deepcopy(BASE)
        m['settings']['shift_s']=1500
        with self.assertRaisesRegex(ModelError,'ФДВ/спросу'):validate(m)
        m['settings']['takt_s']=150
        validate(m)

    def test_joins_never_pair_different_product_ids_after_scrap(self):
        nodes=[
            {'id':'source','kind':'source','name':'Склад'},
            {'id':'a','kind':'operation','name':'A','cycle_s':2,'workers':1,'defect_pct':50},
            {'id':'b','kind':'operation','name':'B','cycle_s':3,'workers':1,'defect_pct':0},
            {'id':'join','kind':'operation','name':'Сборка','cycle_s':1,'workers':1,'defect_pct':0},
            {'id':'qc','kind':'quality','name':'ОТК','cycle_s':1,'workers':1,'defect_pct':0},
            {'id':'buyer','kind':'customer','name':'Клиент'},
        ]
        edges=[{'from':a,'to':b} for a,b in [('source','a'),('source','b'),('a','join'),('b','join'),('join','qc'),('qc','buyer')]]
        settings=dict(BASE['settings'])
        settings.update(shift_s=200,target_units=4,release_units=4,takt_s=50,transport_batch=1,seed=1)
        m=dict(id='independent-example',status='synthetic_demo',name='Тест',nodes=nodes,edges=edges,settings=settings)
        r=simulate(m)
        # При этом воспроизводимом начальном значении генератора для изделия A списываются партии 0 и 2.
        # Прежний движок мог объединить оставшуюся партию A с неподходящей партией B.
        self.assertEqual(r['presented_lot_ids'],[1,3])
        self.assertEqual(r['presented'],2)
        self.assertEqual(r['scrap_simulated'],2)
        self.assertNotIn('rejected',r)

    def test_no_financial_figure_when_inputs_missing(self):
        result=simulate(BASE)
        self.assertEqual(result['financial']['status'],'insufficient_data')
        self.assertIsNone(result['financial']['profit'])

    def test_actual_shift_output_must_be_a_nonnegative_integer(self):
        def payload(value):
            return {'model':BASE,'baseline':BASE,'tools':{'actuals':{'units':value}}}
        for value in (None,0,10,10000):
            validate_workspace(payload(value))
        for value in (-1,1.5,True,10001):
            with self.subTest(value=value),self.assertRaisesRegex(ModelError,'целое число от 0 до 10000'):
                validate_workspace(payload(value))

    def test_actual_customer_counts_are_separate_and_require_a_valid_denominator(self):
        value={'model':BASE,'baseline':BASE,'tools':{'actuals':{'presented_units':8,'accepted_units':6,'rejected_units':1}}}
        validate_workspace(value)
        value['tools']['actuals']['accepted_units']=9
        with self.assertRaisesRegex(ModelError,'не может превышать фактически предъявленное'):
            validate_workspace(value)
        value['tools']['actuals']={'presented_units':0,'accepted_units':0,'rejected_units':None}
        validate_workspace(value)  # Нулевой знаменатель является допустимыми данными; интерфейс не должен отображать процент.
        value['tools']['actuals']['rejected_units']=1
        with self.assertRaisesRegex(ModelError,'не может превышать фактически предъявленное'):
            validate_workspace(value)

    def test_actual_accepted_and_rejected_sum_must_not_exceed_presented(self):
        value={'model':BASE,'baseline':BASE,'tools':{'actuals':{'presented_units':8,'accepted_units':6,'rejected_units':2}}}
        validate_workspace(value)
        value['tools']['actuals']['rejected_units']=3
        with self.assertRaisesRegex(ModelError,'сумма фактически принятых и отклонённых'):
            validate_workspace(value)

    def test_legacy_actual_units_remain_an_actual_acceptance_alias(self):
        value={'model':BASE,'baseline':BASE,'tools':{'actuals':{'units':3}}}
        validate_workspace(value)
        value['tools']['actuals']={'production_fact':3}
        validate_workspace(value)

    def test_confirmed_fishbone_cause_requires_evidence(self):
        value={'model':BASE,'baseline':BASE,'tools':{'fishbone':{'люди':[{'text':'Недостаток обучения','status':'verified','evidence':''}]}}}
        with self.assertRaisesRegex(ModelError,'требуется свидетельство'):
            validate_workspace(value)
        value['tools']['fishbone']['люди'][0]['evidence']='Наблюдение мастера'
        validate_workspace(value)

    def test_tool_text_is_validated_and_legacy_fishbone_is_accepted(self):
        value={'model':BASE,'baseline':BASE,'tools':{'why':['Наблюдение'],'fishbone':{'люди':'Старое сохранённое значение'}}}
        validate_workspace(value)
        value['tools']['why']=['x'*2001]
        with self.assertRaisesRegex(ModelError,'5 почему'):
            validate_workspace(value)

if __name__=='__main__':unittest.main()
