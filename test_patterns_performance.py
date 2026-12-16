import json,sqlite3,unittest
from datetime import date
import investment_performance as p
import spending_patterns,account_names,sync_local

class PerformanceTests(unittest.TestCase):
    def setUp(self):
        self.c=sqlite3.connect(':memory:');p.init(self.c)
    def tearDown(self):self.c.close()
    def test_deposits_and_withdrawals_are_not_returns(self):
        self.assertEqual(p.interval('2026-09-01','2026-09-02',1000,1500,[('2026-09-02',500)])['gain'],0)
        self.assertEqual(p.interval('2026-09-01','2026-09-02',1000,800,[('2026-09-02',-200)])['percent'],0)
        self.assertEqual(p.interval('2026-09-01','2026-09-03',1000,1110,[('2026-09-02',100)])['gain'],10)
    def test_flow_signs_and_ambiguity(self):
        self.assertEqual(p.flow({'type':'cash','subtype':'deposit','amount':-100}),100)
        self.assertEqual(p.flow({'type':'cash','subtype':'withdrawal','amount':100}),-100)
        self.assertIsNone(p.flow({'type':'transfer','subtype':'transfer','amount':100}))
        self.assertIsNone(p.flow({'type':'cash','subtype':'deposit','amount':100}))
        self.assertEqual(p.flow({'type':'cash','subtype':'dividend','amount':-10}),0)
    def test_unknown_flow_blocks_then_manual_classification_restores(self):
        for day,value in [('2026-09-01',1000),('2026-09-02',1100)]:
            p.record(self.c,'i',{'accounts':[{'account_id':'a','balances':{'current':value,'iso_currency_code':'USD'}}]},day)
        self.c.execute('INSERT INTO investment_activity_status VALUES(?,?,?,?,?)',('i','2026-09-01','2026-09-02',None,''))
        tx={'type':'transfer','amount':-100,'name':'Transfer'}
        self.c.execute('INSERT INTO investment_activity VALUES(?,?,?,?,?,?)',('t','i','a','2026-09-02','USD',json.dumps(tx)))
        self.assertIsNone(p.report(self.c)['rows'][-1]['gain'])
        self.assertEqual(len(p.report(self.c)['unresolved']),1)
        self.c.execute('INSERT INTO investment_flow_overrides VALUES(?,?)',('t',100))
        self.assertEqual(p.report(self.c)['rows'][-1]['gain'],0)
        self.c.execute("UPDATE investment_activity_status SET error='Unavailable'")
        self.assertIsNone(p.report(self.c)['rows'][-1]['gain'])
    def test_failed_fetch_preserves_activity(self):
        self.c.execute('INSERT INTO investment_activity VALUES(?,?,?,?,?,?)',('old','i','a','2026-09-01','USD','{}'));self.c.commit()
        def fail(*args):raise RuntimeError('private error detail')
        p.sync(self.c,{'item_id':'i','access_token':'test'},fail)
        self.assertEqual(self.c.execute('SELECT count(*) FROM investment_activity').fetchone()[0],1)
        self.assertEqual(self.c.execute('SELECT error FROM investment_activity_status').fetchone()[0],'Activity unavailable')
    def test_internal_transfers_cancel(self):
        self.assertEqual(p.interval('2026-09-01','2026-09-02',1000,1000,[('2026-09-02',200),('2026-09-02',-200)])['gain'],0)

class PatternTests(unittest.TestCase):
    def test_recurring_confirmation_and_nickname_persistence(self):
        c=sqlite3.connect(':memory:');sync_local.init(c)
        for n,day in enumerate(['2026-06-15','2026-07-15','2026-08-15']):
            sync_local.upsert(c,{'transaction_id':str(n),'account_id':'a','date':day,'amount':20,'name':'Subscription'},{'a':'Checking'})
        result=spending_patterns.recurring(c,date(2026,9,1));self.assertEqual(len(result['rows']),1)
        self.assertEqual(result['monthly'],0)
        c.execute('INSERT INTO recurring_labels VALUES(?,?)',(result['rows'][0]['key'],'confirmed'))
        self.assertEqual(spending_patterns.recurring(c,date(2026,9,1))['monthly'],20)
        account_names.init(c);c.execute('INSERT INTO account_nicknames VALUES(?,?)',('a','Daily spending'))
        self.assertEqual(account_names.accounts(c)[0]['nickname'],'Daily spending')
        self.assertEqual(c.execute('SELECT account_name FROM transactions LIMIT 1').fetchone()[0],'Checking')
        c.close()
