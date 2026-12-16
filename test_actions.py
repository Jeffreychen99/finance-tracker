import json,unittest
from datetime import date,datetime,timezone
import test_tracker,action_items as actions,dashboard,sync_local,budget,investment_data

class ActionTests(unittest.TestCase):
    setUp=test_tracker.TrackerTests.setUp
    tearDown=test_tracker.TrackerTests.tearDown
    def test_account_cleanup_requires_zero_and_history(self):
        actions.init(self.c)
        accounts=[{'account_id':'empty','type':'depository','name':'Checking','balances':{'current':0}}, {'account_id':'unknown','type':'depository','balances':{'current':None}}, {'account_id':'credit','type':'credit','balances':{'current':0}}]
        for a in accounts:
            sync_local.upsert(self.c,{'transaction_id':a['account_id'],'account_id':a['account_id'],'date':'2025-01-01','amount':1},{})
        self.c.execute('INSERT INTO account_snapshots VALUES(?,?,?,?,?)',('x','Bank',json.dumps(accounts),'2026-09-14T00:00:00+00:00',''))
        rows,_=actions.recommendations(self.c,date(2026,9,14))
        self.assertEqual([r['key'] for r in rows if r['key'].startswith('account-')],['account-empty'])
        self.c.execute("UPDATE account_snapshots SET error='Failed'")
        rows,_=actions.recommendations(self.c,date(2026,9,14))
        self.assertFalse(any(r['key'].startswith('account-') for r in rows))
    def test_spending_ranking_and_page(self):
        budget.init(self.c)
        self.c.execute('INSERT INTO budget_settings VALUES(1,?)',(json.dumps({'income':10000,'targets':budget.DEFAULTS}),))
        sync_local.upsert(self.c,{'transaction_id':'food','date':'2026-09-10','amount':2000,'personal_finance_category':{'primary':'FOOD_AND_DRINK','detailed':'FOOD_AND_DRINK_RESTAURANT'}},{})
        rows,_=actions.recommendations(self.c,date(2026,9,14))
        self.assertTrue(any(r['key']=='spend-Dining / drinks' for r in rows))
        self.assertEqual([r['priority'] for r in rows],sorted([r['priority'] for r in rows],reverse=True))
        self.c.commit()
        client=dashboard.app.test_client()
        self.assertEqual(client.get('/actions/').status_code,302)
        self.assertEqual(client.post('/actions/refresh').status_code,403)

if __name__=='__main__':unittest.main()
