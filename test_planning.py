import json,sqlite3,unittest
from datetime import date,timedelta
from unittest.mock import patch
import test_tracker,dashboard,sync_local,wealth,planning,investment_data,income_data,budget,reimbursements,feedback,progress_tracker,category_rules

class PlanningTests(unittest.TestCase):
    setUp=test_tracker.TrackerTests.setUp
    tearDown=test_tracker.TrackerTests.tearDown
    def client(self):
        self.c.commit();client=dashboard.app.test_client();client.get('/')
        with client.session_transaction() as s:self.csrf=s['csrf']
        return client
    def tx(self,tid,amount,category='FOOD_AND_DRINK',sub='FOOD_AND_DRINK_RESTAURANT',day='2026-09-01',merchant='Cafe',account='a'):
        sync_local.upsert(self.c,{'transaction_id':tid,'account_id':account,'date':day,'amount':amount,'merchant_name':merchant,'name':merchant,'personal_finance_category':{'primary':category,'detailed':sub}},{account:'Checking'})
    def test_payroll_reversal_offsets_income_not_spending(self):
        self.tx('pay1',-1000,'INCOME','INCOME_SALARY')
        self.tx('pay2',-1000,'INCOME','INCOME_SALARY')
        self.tx('reversal',1000,'GENERAL_SERVICES','GENERAL_SERVICES_OTHER')
        self.tx('meal',50)
        reimbursements.init(self.c)
        self.c.execute("INSERT INTO income_treatments VALUES('reversal','wage_reversal')")
        result=income_data.report(self.c,'2026-09')
        self.assertEqual(result['total'],1000)
        self.assertEqual(result['wages'],1000)
        self.assertEqual(sum(r[3] for r in result['rows']),1000)
        self.assertEqual(self.c.execute("SELECT sum(amount) FROM budget_transactions WHERE excluded=0 AND amount>0").fetchone()[0],50)
        self.assertEqual(income_data.report(self.c,'2026-09','other')['total'],0)
        self.c.execute("UPDATE transactions SET pending=1 WHERE transaction_id='reversal'")
        self.assertEqual(income_data.report(self.c,'2026-09')['total'],2000)

    def snapshot(self):
        import action_items
        action_items.init(self.c);investment_data.init(self.c)
        a=[{'account_id':'cash','name':'Checking','type':'depository','subtype':'checking','balances':{'current':1000,'iso_currency_code':'USD'}},{'account_id':'debt','name':'Card','type':'credit','balances':{'current':200,'iso_currency_code':'USD'}}]
        self.c.execute('INSERT INTO account_snapshots VALUES(?,?,?,?,?)',('bank','Bank',json.dumps(a),date.today().isoformat(),''))
        inv=[{'account_id':'invest','name':'Brokerage','type':'investment','subtype':'brokerage','balances':{'current':5000,'iso_currency_code':'USD'}},{'account_id':'joint','name':'Joint brokerage','type':'investment','balances':{'current':10000,'iso_currency_code':'USD'}},{'account_id':'ira','name':'IRA','type':'investment','subtype':'ira','balances':{'current':3000,'iso_currency_code':'USD'}}]
        self.c.execute('INSERT INTO account_snapshots VALUES(?,?,?,?,?)',('broker','Broker',json.dumps(inv),date.today().isoformat(),''))
        data={'accounts':inv,'securities':[{'security_id':'usd','type':'cash'}],'holdings':[{'account_id':'invest','security_id':'usd','institution_value':500,'iso_currency_code':'USD'},{'account_id':'ira','security_id':'usd','institution_value':3000,'iso_currency_code':'USD'}]}
        self.c.execute('INSERT INTO investment_snapshots VALUES(?,?,?,?,?)',('broker','Broker',json.dumps(data),date.today().isoformat(),''));self.c.commit()
    def test_cash_breakdown_uses_saved_account_name(self):
        self.snapshot()
        import account_names
        account_names.init(self.c)
        self.c.execute('INSERT INTO account_nicknames VALUES(?,?)',('cash','Everyday checking'))
        row=next(r for r in wealth.report(self.c)['rows'] if r['account_id']=='cash')
        self.assertEqual(row['name'],'Everyday checking')
        self.assertEqual(row['nickname'],'Everyday checking')
        self.assertEqual(row['cash'],1000)
    def test_wealth_deduplicates_and_includes_full_joint_account(self):
        self.snapshot();w=wealth.report(self.c)
        self.assertEqual(w['net'],18800);self.assertEqual(w['liquid'],1500)
        self.c.execute("INSERT INTO wealth_settings VALUES('broker:joint',50,'taxable')")
        self.assertEqual(wealth.report(self.c)['net'],18800)
    def test_cash_survives_newer_balance_snapshot_and_preserves_unknown(self):
        self.snapshot()
        self.c.execute("UPDATE account_snapshots SET updated='2099-01-01' WHERE item_id='broker'")
        w=wealth.report(self.c);by_id={r['id']:r for r in w['rows']}
        self.assertEqual(w['liquid'],1500)
        self.assertEqual(w['retirement_cash'],3000)
        self.assertIsNone(by_id['broker:joint']['cash'])
        self.assertIsNone(by_id['bank:debt']['cash'])
        self.assertEqual(by_id['broker:invest']['cash'],500)
        self.assertNotEqual(by_id['broker:invest']['cash_as_of'],by_id['broker:invest']['as_of'])
        raw=self.c.execute('SELECT data FROM investment_snapshots').fetchone()[0]
        data=json.loads(raw);data['holdings'].append({'account_id':'joint','security_id':'usd','institution_value':17.63,'iso_currency_code':'USD'})
        self.c.execute('UPDATE investment_snapshots SET data=?',(json.dumps(data),))
        self.assertAlmostEqual(wealth.report(self.c)['liquid'],1517.63)

    def test_account_review_payload_omits_balances_and_identifiers(self):
        import ai_tools
        self.snapshot();payload=ai_tools.account_context(self.c)
        self.assertTrue(payload['facts'])
        for row in payload['facts'].values():
            self.assertNotIn('value',row);self.assertNotIn('cash',row);self.assertNotIn('name',row);self.assertNotIn('id',row)
        self.assertTrue(any(not r['cash_available'] for r in payload['facts'].values()))

    def test_manual_assets_and_reserves_not_double_counted(self):
        self.snapshot();client=self.client()
        manual={'csrf':self.csrf,'name':'Shareworks','kind':'illiquid','value':20000,'currency':'USD','as_of':date.today().isoformat(),'share':100}
        self.assertEqual(client.post('/planning/manual',data=manual).status_code,302)
        self.assertEqual(wealth.report(self.c)['net'],38800)
        reserve={'csrf':self.csrf,'name':'Emergency','kind':'emergency','target':5000,'allocated':1000,'due':''}
        self.assertEqual(client.post('/planning/reserve',data=reserve).status_code,302)
        w=wealth.report(self.c);self.assertEqual(w['net'],38800);self.assertEqual(w['unassigned'],500)
        self.assertEqual(client.post('/planning/reserve',data={**reserve,'name':'Taxes','allocated':600}).status_code,400)
        self.assertEqual(client.post('/planning/manual',data={**manual,'value':'nan'}).status_code,400)
        self.assertEqual(client.post('/planning/manual',data={**manual,'csrf':''}).status_code,403)
    def test_shared_income_and_manual_correction_survive_sync(self):
        self.tx('pay',-4000,'INCOME','INCOME_SALARY');self.tx('transfer',-1000,'TRANSFER_IN','TRANSFER_IN_ACCOUNT_TRANSFER');self.c.commit()
        r=income_data.report(self.c,'2026-09');self.assertEqual(r['total'],4000);self.assertEqual(r['wages'],4000)
        client=self.client();self.assertIn('$4000.00',client.get('/?month=2026-09').get_data(as_text=True))
        self.assertEqual(client.post('/planning/income',data={'csrf':self.csrf,'id':'transfer','kind':'wages','month':'2026-09'}).status_code,302)
        self.tx('transfer',-1000,'TRANSFER_IN','TRANSFER_IN_ACCOUNT_TRANSFER');self.c.commit()
        self.assertEqual(income_data.report(self.c,'2026-09')['wages'],5000)
        self.assertEqual(client.post('/planning/income',data={'csrf':self.csrf,'id':'transfer','kind':'reset','month':'2026-09'}).status_code,302)
        self.assertEqual(income_data.report(self.c,'2026-09')['wages'],4000)
    def test_rules_preview_and_priority_and_future_matches(self):
        self.tx('a',10);self.tx('b',20);self.tx('refund',-5);self.tx('other-account',30,account='different');budget.init(self.c)
        self.c.execute('INSERT INTO category_labels VALUES(?,?,?)',('a',*budget.CATEGORY_CHOICES['Personal / other']));self.c.commit()
        client=self.client();self.assertEqual(client.get('/category-rules/preview?id=a').status_code,200)
        self.assertEqual(client.post('/category-rules/save',data={'csrf':self.csrf,'id':'a','pattern':'cafe','category':'Personal / other'}).status_code,302)
        self.tx('future',50);self.c.commit();reimbursements.view(self.c)
        rows=dict(self.c.execute('SELECT transaction_id,category FROM budget_transactions'))
        self.assertEqual(rows['b'],'PERSONAL_CARE');self.assertEqual(rows['future'],'PERSONAL_CARE');self.assertEqual(rows['refund'],'FOOD_AND_DRINK');self.assertEqual(rows['other-account'],'FOOD_AND_DRINK')
        self.c.execute('INSERT INTO category_labels VALUES(?,?,?)',('b',*budget.CATEGORY_CHOICES['Utilities']));self.c.commit();reimbursements.view(self.c)
        self.assertEqual(self.c.execute("SELECT category FROM budget_transactions WHERE transaction_id='b'").fetchone()[0],'RENT_AND_UTILITIES')
    def test_feedback_suppression_context_and_restore(self):
        client=self.client();item={'title':'Review dining','key':'dining','evidence':'High','next':'Review','link':'/'}
        with patch('action_items.in_tab',return_value=[item]):
            r=client.post('/feedback/save',data={'csrf':self.csrf,'tab':'spending','key':feedback.key('spending',item['title']),'status':'incorrect','note':'This includes reimbursements not yet recorded.','metric':'Dining / drinks'})
            self.assertEqual(r.status_code,302)
        self.assertEqual(feedback.apply(self.c,[item],'spending'),[])
        self.assertIn('reimbursements',feedback.context(self.c)[0]['user_correction'])
        self.c.commit()
        self.assertEqual(client.post('/feedback/save',data={'csrf':self.csrf,'tab':'spending','key':feedback.key('spending',item['title']),'status':'active'}).status_code,302)
        self.assertEqual(len(feedback.apply(self.c,[item],'spending')),1)
    def test_progress_excludes_transfers_and_uses_prior_months(self):
        self.tx('june',300,day='2026-06-01');self.tx('july',400,day='2026-07-01');self.tx('aug',500,day='2026-08-01');self.tx('transfer',10000,'TRANSFER_OUT','TRANSFER_OUT_ACCOUNT_TRANSFER',day='2026-08-02');self.c.commit()
        r=progress_tracker.report(self.c,'2026-08');total=r['rows'][0]
        self.assertEqual(total['actual'],500);self.assertEqual(total['baseline'],350);self.assertEqual(total['change'],150)
