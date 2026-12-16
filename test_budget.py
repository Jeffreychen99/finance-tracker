import unittest,sqlite3,json
from datetime import date
import test_tracker
import budget,sync_local,dashboard

class BudgetTests(unittest.TestCase):
    setUp=test_tracker.TrackerTests.setUp
    tearDown=test_tracker.TrackerTests.tearDown
    def test_generic_service_breakdown(self):
        cases=[('OPENAI CHATGPT SUBSCR',20,'ChatGPT subscriptions'),('OPENAI CHATGPT CREDIT',90,'ChatGPT credits'),('OPENAI CHATGPT RESET',27,'ChatGPT resets')]
        for desc,value,label in cases:
            sync_local.upsert(self.c,{'transaction_id':label,'date':'2026-10-01','amount':value,'merchant_name':'OpenAI','name':desc,'personal_finance_category':{'primary':'GENERAL_SERVICES','detailed':'GENERAL_SERVICES_OTHER_GENERAL_SERVICES'}},{})
        row=next(r for r in budget.report(self.c,'2026-10')['rows'] if r['name']=='Personal / other')
        self.assertEqual({r['name']:r['value'] for r in row['children']},{label:value for _,value,label in cases})
        self.assertEqual(sum(r['value'] for r in row['children']),row['actual'])
        self.assertEqual(budget.spending_detail('LOAN_PAYMENTS','LOAN_PAYMENTS_OTHER_PAYMENT','Online Scheduled Payment to ACCT# 1234'),'Scheduled account payment')
        self.assertEqual(budget.spending_detail('GENERAL_SERVICES','GENERAL_SERVICES_OTHER_GENERAL_SERVICES','charge','Local service'),'Local service')
        self.assertEqual(budget.spending_detail('GENERAL_SERVICES','GENERAL_SERVICES_OTHER_GENERAL_SERVICES','unknown'),'Other general services')

    def test_budget_totals(self):
        budget.init(self.c)
        for m,amount in [('05',10000),('06',10000),('07',30000)]:
            sync_local.upsert(self.c,{'transaction_id':m,'date':'2026-'+m+'-01','amount':-amount,'personal_finance_category':{'primary':'INCOME','detailed':'INCOME_WAGES'}},{})
        sync_local.upsert(self.c,{'transaction_id':'food','date':'2026-08-31','amount':500,'personal_finance_category':{'primary':'FOOD_AND_DRINK','detailed':'FOOD_AND_DRINK_RESTAURANT'}},{})
        r=budget.report(self.c,'2026-08',date(2026,9,12))
        self.assertEqual(r['income'],10000);self.assertEqual(r['total'],500)
        food=next(x for x in r['rows'] if x['name']=='Dining / drinks')
        self.assertEqual(food['target'],800);self.assertEqual(food['diff'],-300)
        self.assertFalse(r['current'])
    def test_category_breakdown_sorted_and_net(self):
        for tid,amount in [('Small',10),('Large',100),('Medium',50)]:
            sync_local.upsert(self.c,{'transaction_id':tid,'date':'2026-08-01','amount':amount,'merchant_name':tid,'personal_finance_category':{'primary':'TRANSPORTATION','detailed':'TRANSPORTATION_TAXIS_AND_RIDE_SHARES'}},{})
        self.c.commit()
        page=dashboard.app.test_client().get('/?month=2026-08&category=Transport&scope=guide').get_data(as_text=True)
        detail=dashboard.app.test_client().get('/category-expenses?month=2026-08&category=Transport').get_data(as_text=True)
        self.assertLess(detail.index('Large'),detail.index('Medium'))
        self.assertLess(detail.index('Medium'),detail.index('Small'))
        self.assertIn('3 expenses',detail)
        self.assertIn('aria-expanded="false" aria-controls="guide-detail-1"',page)
        self.assertNotIn('Shared expenses / Venmo reimbursements',page)

    def test_category_labels_survive_sync(self):
        import reimbursements
        budget.init(self.c)
        tx={'transaction_id':'lodging','date':'2026-09-10','amount':237.83,'merchant_name':'Example','personal_finance_category':{'primary':'HOME_IMPROVEMENT','detailed':'HOME_IMPROVEMENT_FURNITURE'}}
        sync_local.upsert(self.c,tx,{})
        self.c.execute("INSERT INTO merchant_labels VALUES('example','FOOD_AND_DRINK','FOOD_AND_DRINK_RESTAURANT')")
        self.c.commit()
        client=dashboard.app.test_client();client.get('/')
        with client.session_transaction() as sess: token=sess['csrf']
        self.assertEqual(client.post('/transactions-edit',data={'csrf':token,'action':'category','category':'Personal / other','ids':'lodging'}).status_code,302)
        sync_local.upsert(self.c,tx,{})
        reimbursements.view(self.c)
        self.assertEqual(self.c.execute('SELECT category FROM transactions').fetchone()[0],'HOME_IMPROVEMENT')
        self.assertEqual(self.c.execute('SELECT category FROM budget_transactions').fetchone()[0],'PERSONAL_CARE')
        self.c.execute('DELETE FROM category_labels')
        self.assertEqual(self.c.execute('SELECT category FROM budget_transactions').fetchone()[0],'FOOD_AND_DRINK')

    def test_merge_preserves_targets_and_reimbursement_credits(self):
        import reimbursements
        budget.init(self.c);reimbursements.init(self.c)
        self.c.execute("DELETE FROM app_migrations WHERE name='merge_personal_categories'")
        old=dict(budget.DEFAULTS);old['Personal / other']=7;old['Shopping / home']=3;old['Entertainment / travel']=8
        self.c.execute('INSERT INTO budget_settings VALUES(1,?)',(json.dumps({'income':15000,'targets':old}),))
        self.c.execute("INSERT INTO category_reimbursements VALUES('receipt','Entertainment / travel','2026-08')")
        budget.init(self.c);first=budget.settings(self.c)
        self.assertEqual(first['targets']['Personal / other'],18)
        self.assertEqual(sum(first['targets'].values()),sum(old.values()))
        self.assertEqual(self.c.execute('SELECT category FROM category_reimbursements').fetchone()[0],'Personal / other')
        budget.init(self.c);self.assertEqual(budget.settings(self.c),first)
        self.assertNotIn('Travel / lodging',budget.CATEGORY_CHOICES)

    def test_monthly_progress_and_sort(self):
        budget.init(self.c)
        self.c.execute('INSERT INTO budget_settings VALUES(1,?)',(json.dumps({'income':10000,'targets':budget.DEFAULTS}),))
        for tid,amount,cat in [('food',900,'FOOD_AND_DRINK'),('home',3000,'HOME_IMPROVEMENT')]:
            sync_local.upsert(self.c,{'transaction_id':tid,'date':'2026-09-01','amount':amount,'personal_finance_category':{'primary':cat,'detailed':''}},{})
        r=budget.report(self.c,'2026-09',date(2026,9,15))
        self.assertEqual(r['rows'][0]['name'],'Personal / other')
        self.assertEqual(r['progress']['target'],8000)
        self.assertEqual(r['progress']['expected'],4000)
        self.assertEqual(r['progress']['difference'],-100)
        self.assertEqual(budget.report(self.c,'2026-09',date(2026,10,1))['progress']['expected'],8000)
        self.assertEqual(budget.report(self.c,'2026-09',date(2026,8,1))['progress']['expected'],0)

    def test_refresh_and_inline_categories(self):
        from unittest.mock import patch
        sync_local.upsert(self.c,{'transaction_id':'trip','date':'2026-09-10','amount':200},{})
        self.c.commit()
        client=dashboard.app.test_client();page=client.get('/?month=2026-09').get_data(as_text=True)
        detail=client.get('/category-expenses?month=2026-09&category=Personal%20/%20other').get_data(as_text=True)
        self.assertIn('Category for',detail)
        self.assertNotIn('Edit labels',page)
        self.assertNotIn('Spend by category',page)
        self.assertNotIn('<th>Reimbursed</th>',page)
        with client.session_transaction() as sess: token=sess['csrf']
        with patch('sync_local.main') as sync:
            self.assertEqual(client.post('/refresh').status_code,403)
            self.assertEqual(client.post('/refresh',data={'csrf':token}).status_code,204)
            sync.assert_called_once()
            dashboard.refresh_lock.acquire()
            try: self.assertEqual(client.post('/refresh',data={'csrf':token}).status_code,409)
            finally: dashboard.refresh_lock.release()
    def test_tax_and_override(self):
        self.assertFalse(budget.tax_payment("TRANSPORTATION","TRANSPORTATION_TAXIS_AND_RIDE_SHARES","Uber"))
        self.assertEqual(sync_local.classify_exclusion('','IRS USATAXPYMT','TRANSFER_OUT','TRANSFER_OUT_ACCOUNT_TRANSFER')[0],0)
        self.assertEqual(sync_local.classify_exclusion('','Transfer','TRANSFER_OUT','TRANSFER_OUT_ACCOUNT_TRANSFER')[0],1)
        budget.init(self.c)
        sync_local.upsert(self.c,{'transaction_id':'external','amount':100,'name':'Transfer','personal_finance_category':{'primary':'TRANSFER_OUT','detailed':'TRANSFER_OUT_ACCOUNT_TRANSFER'}},{})
        self.c.execute("INSERT INTO transaction_overrides VALUES('external',0)")
        sync_local.reclassify_all(self.c)
        self.assertEqual(self.c.execute("SELECT excluded FROM transactions WHERE transaction_id='external'").fetchone()[0],0)
    def test_forms_validation_and_persistence(self):
        client=dashboard.app.test_client();client.get('/')
        with client.session_transaction() as sess: token=sess['csrf']
        values={'csrf':token,'income':'10000','month':'2026-08',**budget.DEFAULTS}
        self.assertEqual(client.post('/budget-settings',data=values).status_code,302)
        self.assertEqual(budget.settings(self.c)['income'],10000)
        values['income']='nan'
        self.assertEqual(client.post('/budget-settings',data=values).status_code,400)
        self.assertEqual(client.post('/budget-settings',data={}).status_code,403)

if __name__=='__main__':unittest.main()

class SpendingChartTests(unittest.TestCase):
    setUp=test_tracker.TrackerTests.setUp
    tearDown=test_tracker.TrackerTests.tearDown
    def test_subcategory_totals_and_negative_net_category(self):
        from unittest.mock import patch
        for tid,amount,sub in [('dinner',100,'RESTAURANT'),('coffee',20,'COFFEE')]:
            sync_local.upsert(self.c,{'transaction_id':tid,'date':'2026-09-01','amount':amount,'personal_finance_category':{'primary':'FOOD_AND_DRINK','detailed':'FOOD_AND_DRINK_'+sub}},{})
        with patch('reimbursements.category_credits',return_value=[('Dining / drinks',150)]):
            result=budget.report(self.c,'2026-09')
        row=next(r for r in result['rows'] if r['name']=='Dining / drinks')
        self.assertEqual(row['actual'],-30)
        self.assertEqual(sum(x['value'] for x in row['children']),120)
        self.assertEqual(row['credit'],150)
        self.assertTrue(all(x['value']>=0 for x in result['chart_groups']))
        self.assertEqual(result['chart_total'],0)
