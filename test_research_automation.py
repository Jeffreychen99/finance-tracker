import unittest,json,sqlite3
from datetime import date,timedelta
from unittest.mock import patch
import test_tracker,dashboard,investment_data,classification_jobs,ai_tools
class ResearchTests(unittest.TestCase):
    setUp=test_tracker.TrackerTests.setUp
    tearDown=test_tracker.TrackerTests.tearDown
    def seed(self):
        investment_data.init(self.c)
        data={'accounts':[{'account_id':'a','name':'Brokerage'}],'securities':[{'security_id':'s','ticker_symbol':'TEST','name':'Test Fund','type':'mutual fund'}],'holdings':[{'account_id':'a','security_id':'s','institution_value':100,'iso_currency_code':'USD'}]}
        self.c.execute('INSERT INTO investment_snapshots VALUES(?,?,?,?,?)',('i','Broker',json.dumps(data),'2026-09-17',''));self.c.commit()
    def test_automatic_classification_applies_only_missing_fields(self):
        self.seed();classification_jobs.init(self.c)
        self.c.execute("INSERT INTO investment_labels VALUES('i:s',?)",(json.dumps({'asset':'Bonds'}),));self.c.commit()
        result={'created':'2026-09-17','web_sources':{'https://issuer.example/fund':'Issuer'},'data':{'classifications':[{'ticker':'TEST','asset':'Equity','region':'US','url':'https://issuer.example/fund'}]}}
        classification_jobs._lock.acquire()
        with patch('ai_tools.research_classifications',side_effect=[result,None]):classification_jobs.run(dashboard.DB)
        label=json.loads(self.c.execute("SELECT data FROM investment_labels WHERE security_key='i:s'").fetchone()[0])
        self.assertEqual(label['asset'],'Bonds');self.assertEqual(label['region'],'US')
    def test_earnings_filters_unknown_expired_and_duplicates(self):
        self.seed()
        raw=json.loads(self.c.execute('SELECT data FROM investment_snapshots').fetchone()[0]);raw['securities'][0]['type']='equity'
        self.c.execute('UPDATE investment_snapshots SET data=?',(json.dumps(raw),));self.c.commit()
        client=dashboard.app.test_client();client.get('/')
        with client.session_transaction() as session:csrf=session['csrf']
        event={'ticker':'TEST','name':'Test','date':(date.today()+timedelta(days=2)).isoformat(),'importance':'2','street':'Buy','street_url':'https://not-a-source.example','url':'https://issuer.example','bullets':[],'details':''}
        response={'data':{'events':[event,dict(event),dict(event,ticker='NOTOWNED')],'caveat':''},'web_sources':{'https://issuer.example':'Issuer'}}
        with patch('ai_tools.llm_client.request_json',return_value=response):r=client.post('/ai-tools/earnings',data={'csrf':csrf})
        self.assertEqual(r.status_code,200);events=r.get_json()['data']['events'];self.assertEqual(len(events),1)
        self.assertEqual(events[0]['weight'],100);self.assertEqual(events[0]['street'],'Analyst consensus not verified')

    def test_market_events_without_owned_ticker_are_included(self):
        self.seed()
        client=dashboard.app.test_client();client.get('/')
        with client.session_transaction() as session:csrf=session['csrf']
        event={'kind':'Market event','affected_tickers':[],'ticker':'','name':'Fed decision','date':(date.today()+timedelta(days=3)).isoformat(),'importance':'3','street':'','street_url':'','url':'https://federalreserve.gov/calendar','bullets':['Rates affect equity valuations'],'details':''}
        response={'data':{'events':[event,dict(event,date='unconfirmed')],'caveat':''},'web_sources':{event['url']:'Federal Reserve'}}
        with patch('ai_tools.llm_client.request_json',return_value=response):r=client.post('/ai-tools/earnings',data={'csrf':csrf})
        self.assertEqual(r.status_code,200)
        self.assertEqual(len(r.get_json()['data']['events']),1)
        self.assertEqual(r.get_json()['data']['events'][0]['name'],'Fed decision')
