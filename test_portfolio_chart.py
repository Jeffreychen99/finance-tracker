import unittest
from datetime import date
import portfolio_chart

class ChartTests(unittest.TestCase):
    def chart(self, rows):
        return portfolio_chart.build({'currency':'USD','rows':rows},date(2026,9,17))
    def test_thirty_day_window(self):
        chart=portfolio_chart.build({'currency':'USD','rows':[{'day':d,'value':100} for d in ['2026-09-29','2026-09-30','2026-10-29']]},date(2026,10,29),days=30)
        self.assertEqual(chart['days'],30)
        self.assertEqual([p['x'] for p in chart['points']],[65,505])

    def test_empty_and_single_point(self):
        self.assertEqual(self.chart([])['points'],[])
        chart=self.chart([{'day':'2026-09-17','value':100}])
        self.assertFalse(chart['adjusted'])
        self.assertEqual(len(chart['points']),1)
    def test_window_and_missing_days(self):
        chart=self.chart([{'day':day,'value':100} for day in ['2026-09-10','2026-09-11','2026-09-17']])
        self.assertEqual([p['x'] for p in chart['points']],[65,505])
        self.assertFalse(chart['adjusted'])
    def test_compounds_verified_returns(self):
        chart=self.chart([{'day':'2026-09-11','value':100},{'day':'2026-09-12','value':220,'percent':10,'reason':''},{'day':'2026-09-17','value':242,'percent':10,'reason':''}])
        self.assertTrue(chart['adjusted'])
        self.assertAlmostEqual(chart['points'][-1]['value'],21)
    def test_coverage_change_falls_back_to_value(self):
        chart=self.chart([{'day':'2026-09-11','value':100},{'day':'2026-09-17','value':220,'percent':None,'reason':'Account coverage changed'}])
        self.assertFalse(chart['adjusted'])
        self.assertEqual(chart['points'][-1]['value'],220)

class BackfillTests(unittest.TestCase):
    def test_reconstruction_uses_closes_without_inventing_unknown_prices(self):
        import sqlite3,json,historical_prices
        c=sqlite3.connect(':memory:');historical_prices.init(c)
        prices={'2026-09-10':90,'2026-09-11':92,'2026-09-14':95,'2026-09-15':97,'2026-09-16':99,'2026-09-17':100}
        c.execute('INSERT INTO historical_quotes VALUES(?,?,?,?)',('TEST','2026-09-17',json.dumps({'currency':'USD','prices':prices}),''))
        p={'net':1200,'gross':1200,'currency':'USD','holdings':[{'ticker':'TEST','quantity':10,'value':1000},{'ticker':'UNKNOWN','quantity':1,'value':200}]}
        result=historical_prices.reconstruct(c,p,date(2026,9,17))
        self.assertEqual(len(result['rows']),7)
        self.assertEqual([r['value'] for r in result['rows'][:3]],[1120,1120,1120])
        self.assertEqual(result['rows'][-1]['value'],1200)
        self.assertAlmostEqual(result['coverage'],100*1000/1200)
        c.close()
    def test_reconstruction_honors_four_day_limit_and_ignores_future_quotes(self):
        import sqlite3,json,historical_prices
        c=sqlite3.connect(':memory:')
        historical_prices.init(c)
        prices={'2026-09-16':120,'2026-09-10':100}
        c.execute('INSERT INTO historical_quotes VALUES(?,?,?,?)',('TEST','2026-09-16',json.dumps({'currency':'USD','prices':prices}),''))
        portfolio={'net':100,'gross':100,'currency':'USD','holdings':[{'ticker':'TEST','quantity':1,'value':100}]}
        result=historical_prices.reconstruct(c,portfolio,date(2026,9,14),days=2)
        self.assertEqual([row['value'] for row in result['rows']],[100,100])
        self.assertIsNone(historical_prices.reconstruct(c,portfolio,date(2026,9,15),days=2))
        c.close()

    def test_no_history_returns_no_estimate(self):
        import sqlite3,historical_prices
        c=sqlite3.connect(':memory:')
        self.assertIsNone(historical_prices.reconstruct(c,{'net':100,'gross':100,'currency':'USD','holdings':[]}))
        c.close()

class DailyMoversTests(unittest.TestCase):
    def test_ten_largest_percentage_moves_sorted_by_signed_gain(self):
        import sqlite3,json,historical_prices
        from unittest.mock import patch
        c=sqlite3.connect(':memory:');historical_prices.init(c);holdings=[]
        for i,change in enumerate([-12,-10,-8,-6,-4,-2,1,3,5,7,9,11]):
            ticker='T'+str(i)
            c.execute('INSERT INTO historical_quotes VALUES(?,?,?,?)',(ticker,'2026-09-18',json.dumps({'currency':'USD','prices':{'2026-09-17':100,'2026-09-18':100+change}}),''))
            holdings.append({'ticker':ticker,'key':ticker,'name':ticker,'type':'equity','quantity':100 if change==1 else 1,'value':(100+change)*(100 if change==1 else 1)})
        with patch('investment_data.business_area',return_value='Tech'):
            result=historical_prices.daily_movement(c,{'currency':'USD','holdings':holdings},date(2026,9,18))
        self.assertEqual([r['value'] for r in result['movers']],[11,9,7,5,3,-4,-6,-8,-10,-12])
        self.assertEqual(result['dollar_movers'][0]['value'],100)
        self.assertEqual([r['value'] for r in result['dollar_movers']],[100,11,9,7,5,-4,-6,-8,-10,-12])
        self.assertEqual(result['dates'],[('2026-09-17','2026-09-18')])
        c.close()

class QuoteCacheTests(unittest.TestCase):
    def test_same_day_old_cache_refreshes_but_fresh_cache_does_not(self):
        import tempfile,sqlite3,json,historical_prices
        from pathlib import Path
        from datetime import datetime,timezone,timedelta
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as tmp:
            db=str(Path(tmp)/'quotes.db')
            with sqlite3.connect(db) as c:
                historical_prices.init(c)
                c.execute('INSERT INTO historical_quotes VALUES(?,?,?,?)',('AMD',(datetime.now(timezone.utc)-timedelta(hours=2)).isoformat(),json.dumps({'prices':{}}),''))
            report={'holdings':[{'ticker':'AMD','type':'equity'}]}
            with patch('investment_data.report',return_value=report),patch('historical_prices.fetch',return_value=('AMD',{'prices':{}},'')) as fetch:
                historical_prices.refresh(db)
                self.assertEqual(fetch.call_count,1)
                historical_prices.refresh(db)
                self.assertEqual(fetch.call_count,1)
                historical_prices.refresh(db,force=True)
                self.assertEqual(fetch.call_count,2)
