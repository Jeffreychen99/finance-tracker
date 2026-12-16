import json,sqlite3,unittest
from unittest.mock import patch
import test_tracker,dashboard,local_backups,account_names,review_changes,historical_prices

class LocalImprovementsTests(unittest.TestCase):
    setUp=test_tracker.TrackerTests.setUp
    tearDown=test_tracker.TrackerTests.tearDown
    def test_backup_restore_preserves_history_and_keeps_recovery_copy(self):
        account_names.init(self.c)
        self.c.execute("INSERT INTO account_nicknames VALUES('a','Checking')");self.c.commit()
        path=local_backups.create(dashboard.DB)
        self.assertEqual(path.stat().st_mode&0o777,0o600)
        payload=json.loads(path.read_text());self.assertNotIn('transactions',payload['tables'])
        self.c.execute("UPDATE account_nicknames SET nickname='Changed'");self.c.commit()
        local_backups.restore(dashboard.DB,path.name)
        self.assertEqual(self.c.execute('SELECT nickname FROM account_nicknames').fetchone()[0],'Checking')
        self.assertEqual(len(local_backups.listing(dashboard.DB)),2)
    def test_invalid_backup_is_rejected_before_mutation(self):
        account_names.init(self.c);self.c.execute("INSERT INTO account_nicknames VALUES('a','Keep')");self.c.commit()
        path=local_backups.create(dashboard.DB);data=json.loads(path.read_text());data['tables']['transactions']={'columns':[],'rows':[]};path.write_text(json.dumps(data))
        with self.assertRaises(ValueError):local_backups.restore(dashboard.DB,path.name)
        self.assertEqual(self.c.execute('SELECT nickname FROM account_nicknames').fetchone()[0],'Keep')
        with self.assertRaises(ValueError):local_backups.resolve(dashboard.DB,'../finance.db')
    def test_investment_get_does_not_fetch_prices(self):
        with patch('historical_prices.refresh',side_effect=AssertionError('blocking I/O')):
            response=dashboard.app.test_client().get('/investments/')
        self.assertEqual(response.status_code,200)
    def test_shell_does_not_render_financial_reports(self):
        with patch('budget.report',side_effect=AssertionError('duplicate report')):
            response=dashboard.app.test_client().get('/',headers={'Sec-Fetch-Dest':'document'})
        self.assertEqual(response.status_code,200);self.assertLess(len(response.data),4000)
    def test_quote_refresh_requires_csrf(self):
        self.assertEqual(dashboard.app.test_client().post('/investments/quotes/refresh').status_code,403)
    def test_unchanged_advice_is_not_new(self):
        old={'spending':[{'title':'Review dining','evidence_ids':['month']}],'evidence':{'month':{'total':100}}}
        review={'spending':[{'title':'Review dining','evidence_ids':['month']}],'investments':[]}
        review_changes.annotate(review,old,{'month':{'total':100}})
        self.assertEqual(review['spending'][0]['change'],'Unchanged')
        review_changes.annotate(review,old,{'month':{'total':200}})
        self.assertEqual(review['spending'][0]['change'],'Updated')
    def test_request_cache_does_not_survive_next_request(self):
        from request_cache import memoize
        calls=[]
        @memoize
        def report(c):calls.append(1);return {'value':len(calls)}
        with dashboard.app.test_request_context('/'):
            first=report(self.c);first['value']=999
            self.assertEqual(report(self.c)['value'],1)
        with dashboard.app.test_request_context('/'):
            self.assertEqual(report(self.c)['value'],2)
    def test_trade_example_is_calculated_and_setup_issues_are_separate(self):
        import action_details
        review={'investments':[{'title':'Reduce a concentrated position','action':'Compare a 10% target.','scenario':{'ticker':'TEST','target_percent':'10'}},{'title':'Fix unknown look-through','action':'Check unmapped funds.'}],'accounts':[]}
        action_details.partition(review)
        facts={'portfolio':{'net':10000,'currency':'USD'},'position_sizing':[{'ticker':'TEST','value':2000,'quantity':20,'price':100,'price_date':'2026-09-18'}]}
        action_details.size_examples(review,facts)
        self.assertEqual(len(review['accounts']),1)
        self.assertEqual(review['investments'][0]['sizing_example']['shares'],10)
        review['investments'][0]['scenario']['target_percent']='nan'
        review['investments'][0].pop('sizing_example')
        action_details.size_examples(review,facts)
        self.assertNotIn('sizing_example',review['investments'][0])
    def test_holdings_pagination_does_not_render_all_positions(self):
        import investment_data
        investment_data.init(self.c)
        payload={'accounts':[{'account_id':'a','name':'Brokerage'}],'securities':[{'security_id':str(i),'ticker_symbol':'TEST'+str(i),'type':'equity','name':'Example '+str(i)} for i in range(25)],'holdings':[{'account_id':'a','security_id':str(i),'institution_value':100,'quantity':1,'iso_currency_code':'USD'} for i in range(25)]}
        self.c.execute('INSERT INTO investment_snapshots VALUES(?,?,?,?,?)',('i','Broker',json.dumps(payload),'2026-09-18',''));self.c.commit()
        response=dashboard.app.test_client().get('/investments/holdings?page=2').get_json()
        self.assertEqual(response['total'],25);self.assertEqual(response['pages'],3)
        self.assertEqual(response['html'].count('<tr>'),5)
    def test_parallel_sync_keeps_independent_cursors(self):
        import sync_local,threading
        barrier=threading.Barrier(2)
        items=[{'item_id':i,'access_token':i,'institution':{'name':i}} for i in ('one','two')]
        def post(path,payload):
            ident=payload['access_token']
            if path=='/accounts/get':
                barrier.wait(timeout=2)
                return {'accounts':[{'account_id':ident,'name':'Checking'}]}
            return {'added':[{'transaction_id':ident,'account_id':ident,'date':'2026-09-18','amount':10}],'next_cursor':'cursor-'+ident,'has_more':False}
        with patch('sync_local.items',return_value=items),patch('sync_local.post',side_effect=post):sync_local.main()
        self.assertEqual(dict(self.c.execute('SELECT item_id,cursor FROM sync_state')),{'one':'cursor-one','two':'cursor-two'})
        self.assertEqual(self.c.execute('SELECT count(*) FROM transactions').fetchone()[0],2)

class NewsActionSizingTests(unittest.TestCase):
    def test_news_reduction_is_aggregated_and_capped(self):
        import action_details
        portfolio={'holdings':[{'ticker':'AAA','type':'equity','quantity':10,'value':100},{'ticker':'AAA','type':'equity','quantity':20,'value':200}]}
        asset={'ticker':'AAA','trade_percent':'25'}
        result={'data':{'stories':[{'assets':[asset]}]}}
        action_details.size_news_actions(result,portfolio)
        self.assertIn('Sell 7.5 shares',asset['trade_example'])
        for invalid in ('NaN','101','-1',''):
            asset['trade_percent']=invalid
            action_details.size_news_actions(result,portfolio)
            self.assertNotIn('trade_example',asset)
        portfolio['holdings'][0]['quantity']=-1
        asset['trade_percent']='25'
        action_details.size_news_actions(result,portfolio)
        self.assertNotIn('trade_example',asset)
