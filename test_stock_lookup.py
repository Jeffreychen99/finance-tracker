import json,unittest,time
from datetime import datetime,timezone
from unittest.mock import patch
import test_tracker
import investment_data
import stock_lookup as stocks

class StockLookupTests(unittest.TestCase):
    setUp=test_tracker.TrackerTests.setUp
    tearDown=test_tracker.TrackerTests.tearDown
    def seed(self):
        investment_data.init(self.c);stocks.init(self.c)
        raw={'accounts':[{'account_id':'a','name':'Taxable'},{'account_id':'b','name':'IRA'}],
          'securities':[{'security_id':'s','name':'Example Company','ticker_symbol':'TEST','type':'equity'}],
          'holdings':[{'account_id':'a','security_id':'s','iso_currency_code':'USD','quantity':10,'institution_value':1000,'cost_basis':800},
           {'account_id':'b','security_id':'s','iso_currency_code':'USD','quantity':5,'institution_value':500,'cost_basis':450}]}
        self.c.execute('INSERT INTO investment_snapshots VALUES(?,?,?,?,?)',('i','Broker',json.dumps(raw),'2026-12-02',''))
        data={'currency':'USD','prices':{'2026-12-01':100,'2026-12-02':104},'quote_time':1796245200,'meta':{'symbol':'TEST','shortName':'Example Company'}}
        self.c.execute('INSERT INTO stock_lookup_quotes VALUES(?,?,?,?)',('TEST','2026-12-02T21:00:00+00:00',json.dumps(data),''));self.c.commit()
        return data
    def test_direct_positions_reconcile_accounts_and_current_quantity_daily_estimate(self):
        data=self.seed();positions,catalog=stocks.owned(self.c,'TEST');s=stocks.summary('TEST',data,positions)
        self.assertEqual(s['shares'],15);self.assertEqual(s['value'],1560);self.assertEqual(s['day_gain'],60)
        self.assertEqual(s['percent'],4);self.assertEqual(s['unrealized'],310)
        self.assertEqual(sum(p['day_gain'] for p in s['positions']),s['day_gain'])
        self.assertEqual(len(catalog),1);self.assertEqual(len(s['positions']),2)
    def test_missing_quantity_and_cost_basis_do_not_become_zero_or_partial_totals(self):
        data=self.seed();p=[{'shares':None,'cost_basis':None}];s=stocks.summary('TEST',data,p)
        for key in ('shares','value','day_gain','unrealized'):self.assertIsNone(s[key])
        self.assertIsNone(p[0]['day_gain'])
    def test_short_position_daily_loss_is_signed_but_unrealized_not_guessed(self):
        data=self.seed();s=stocks.summary('TEST',data,[{'shares':-10,'cost_basis':1000}])
        self.assertEqual(s['day_gain'],-40);self.assertIsNone(s['unrealized'])
    def test_non_usd_and_missing_prior_close_do_not_invent_dollar_results(self):
        data=self.seed();data['currency']='EUR';data['meta']['fiftyTwoWeekLow']=25
        s=stocks.summary('TEST',data,[{'shares':10,'cost_basis':800}])
        self.assertIsNone(s['price']);self.assertIsNone(s['day_gain']);self.assertFalse(s['currency_supported']);self.assertEqual(s['meta'],{})
        data['currency']='USD';data['prices']={'2026-12-02':104};s=stocks.summary('TEST',data,[])
        self.assertEqual(s['price'],104);self.assertIsNone(s['change'])
    def test_lookup_renders_saved_data_without_network_and_has_shared_tab(self):
        self.seed();client=test_tracker.dashboard.app.test_client()
        with patch('historical_prices.fetch',side_effect=AssertionError('network on render')):
            response=client.get('/stocks/?symbol=TEST')
            result=client.get('/stocks/result?symbol=TEST')
        self.assertEqual(response.status_code,200);html=response.get_data(as_text=True)
        self.assertIn('Your daily gain / loss',html);self.assertIn('Broker',html);self.assertIn('/stocks/',html)
        self.assertEqual(result.status_code,200);self.assertFalse(result.json['running'])
        self.assertEqual(client.post('/stocks/refresh',data={'symbol':'TEST'}).status_code,403)
        self.assertEqual(client.get('/stocks/result?symbol=../../etc/passwd').status_code,400)
    def test_unknown_stock_and_invalid_symbol_keep_truthful_empty_state(self):
        self.seed();client=test_tracker.dashboard.app.test_client()
        html=client.get('/stocks/?symbol=OTHER').get_data(as_text=True)
        self.assertIn('No direct holdings',html);self.assertIn('Price history is unavailable',html)
        self.assertNotIn('$0.00',html)
        self.assertIn('Enter a ticker',client.get('/stocks/?symbol=%3Cscript%3E').get_data(as_text=True))
    def test_class_share_normalization_and_unsupported_input(self):
        self.assertEqual(stocks.symbol(' brk.b '),'BRK-B')
        with self.assertRaises(ValueError):stocks.symbol('AAPL/../../')

    def test_failed_refresh_preserves_saved_quote_and_releases_worker(self):
        self.seed()
        with patch('historical_prices.fetch',side_effect=RuntimeError('offline')):
            self.assertTrue(stocks.start('TEST',force=True))
            for _ in range(200):
                with stocks._lock:running='TEST' in stocks._jobs
                if not running:break
                time.sleep(.01)
            self.assertFalse(running)
        saved=stocks.read('TEST')
        self.assertEqual(saved['price'],104)
        self.assertIn('unavailable',saved['error'])

    def test_directory_aggregates_positions_sorts_by_size_and_keeps_unknown_last(self):
        self.seed()
        data={'accounts':[{'account_id':'c','name':'Other'}], 'securities':[], 'holdings':[]}
        for ticker,value in [('SMALL',20),('BIG',5000),('TEST',100),('UNKNOWN',None)]:
            data['securities'].append({'security_id':ticker,'ticker_symbol':ticker,'name':ticker+' Company','type':'equity'})
            data['holdings'].append({'account_id':'c','security_id':ticker,'iso_currency_code':'USD','quantity':1,'institution_value':value,'cost_basis':None})
        self.c.execute('INSERT INTO investment_snapshots VALUES(?,?,?,?,?)',('other','Other',json.dumps(data),'2026-12-03','offline'));self.c.commit()
        _,catalog=stocks.owned(self.c)
        self.assertEqual([s['symbol'] for s in catalog],['BIG','TEST','SMALL','UNKNOWN'])
        self.assertEqual(catalog[1]['reported_value'],1600)
        self.assertEqual(catalog[1]['shares'],16)
        self.assertTrue(catalog[1]['stale'])
        self.assertIsNone(catalog[-1]['reported_value'])
        with patch('historical_prices.fetch',side_effect=AssertionError('No network on render')):
            html=test_tracker.dashboard.app.test_client().get('/stocks/').get_data(as_text=True)
        self.assertLess(html.index('data-stock-search="BIG'),html.index('data-stock-search="TEST'))
        self.assertIn('$1,600.00',html)
        self.assertIn('stock-no-matches',html)

    def test_directory_does_not_limit_to_twelve_tickers_or_guess_partial_values(self):
        self.seed()
        data={'accounts':[{'account_id':'a'}], 'securities':[], 'holdings':[]}
        for i in range(20):
            ticker='T'+str(i)
            data['securities'].append({'security_id':ticker,'ticker_symbol':ticker,'name':ticker,'type':'equity'})
            data['holdings'].append({'account_id':'a','security_id':ticker,'iso_currency_code':'USD','quantity':1,'institution_value':i,'cost_basis':None})
        data['securities'].append({'security_id':'s','ticker_symbol':'TEST','type':'equity'})
        data['holdings'].append({'account_id':'a','security_id':'s','iso_currency_code':'USD','quantity':1,'institution_value':None})
        self.c.execute('INSERT INTO investment_snapshots VALUES(?,?,?,?,?)',('more','More',json.dumps(data),'2026-12-03',''));self.c.commit()
        _,catalog=stocks.owned(self.c)
        self.assertEqual(len(catalog),21)
        self.assertIsNone(next(s for s in catalog if s['symbol']=='TEST')['reported_value'])
        html=test_tracker.dashboard.app.test_client().get('/stocks/').get_data(as_text=True)
        self.assertEqual(html.count('data-stock-search='),21)
