import json,time,unittest
from unittest.mock import patch,Mock
import test_tracker,stock_history,stock_lookup,historical_prices

class HistoryTests(unittest.TestCase):
    setUp=test_tracker.TrackerTests.setUp
    tearDown=test_tracker.TrackerTests.tearDown
    def wait(self):
        for _ in range(300):
            with stock_history._lock:running=bool(stock_history._jobs)
            if not running:return
            time.sleep(.01)
        self.fail('History worker did not finish')
    def test_ranges_validate_auth_and_reads_never_fetch(self):
        client=test_tracker.dashboard.app.test_client();client.get('/stocks/')
        self.assertEqual(client.get('/stocks/history?symbol=AAPL&span=bad').status_code,400)
        self.assertEqual(client.post('/stocks/history',data={'symbol':'AAPL','span':'1d'}).status_code,403)
        with patch('historical_prices.fetch',side_effect=AssertionError('network on read')):
            self.assertEqual(client.get('/stocks/history?symbol=AAPL&span=1d').json['points'],[])
    def test_all_requested_spans_use_allowlisted_intervals_and_cache(self):
        for span,args in stock_history.RANGES.items():
            with patch('historical_prices.fetch',return_value=('TEST',{'currency':'USD','meta':{'symbol':'TEST'},'prices':{'2026-12-03':100},'series':[]},'')) as fetch:
                self.assertTrue(stock_history.start(test_tracker.dashboard.DB,'TEST',span));self.wait()
                fetch.assert_called_once_with('TEST',*args)
                self.assertEqual(stock_history.read(test_tracker.dashboard.DB,'TEST',span)['points'][0]['price'],100)
                stock_history.start(test_tracker.dashboard.DB,'TEST',span);fetch.assert_called_once()
    def test_failed_update_preserves_prior_points_and_does_not_mislabel_currency(self):
        db=test_tracker.dashboard.DB
        with patch('historical_prices.fetch',return_value=('TEST',{'currency':'USD','prices':{'2026-12-03':100}},'')):
            stock_history.start(db,'TEST','1y');self.wait()
        with patch('historical_prices.fetch',return_value=('TEST',{},'offline')):
            stock_history.start(db,'TEST','1y',True);self.wait()
        data=stock_history.read(db,'TEST','1y');self.assertEqual(data['points'][0]['price'],100);self.assertEqual(data['error'],'offline')
        with patch('historical_prices.fetch',return_value=('OTHER',{'currency':'EUR','prices':{'2026-12-03':100}},'')):
            stock_history.start(db,'OTHER','1y');self.wait()
        self.assertEqual(stock_history.read(db,'OTHER','1y')['points'],[])
    def test_intraday_points_keep_times_and_daily_portfolio_fetch_default_stays_three_months(self):
        response=Mock();response.json.return_value={'chart':{'result':[{'timestamp':[1796302800,1796303100],'indicators':{'quote':[{'close':[100,101]}]},'meta':{'symbol':'TEST','currency':'USD','regularMarketPrice':101,'regularMarketTime':1796303100}}]}}
        with patch('historical_prices.requests.get',return_value=response) as request:
            _,data,error=historical_prices.fetch('TEST','1d','5m')
            self.assertFalse(error);self.assertEqual(len(data['series']),2);self.assertIn('T',data['series'][0]['day']);self.assertNotEqual(data['series'][0]['day'],data['series'][1]['day'])
            self.assertIn('range=1d&interval=5m',request.call_args.args[0])
            historical_prices.fetch('TEST');self.assertIn('range=3mo&interval=1d',request.call_args.args[0])
        with self.assertRaises(ValueError):historical_prices.fetch('TEST','invalid','1d')
