import json,os,sqlite3,unittest
from datetime import datetime,timezone
from unittest.mock import Mock,patch
import test_tracker,dashboard,ai_tools,llm_client,ai_review,sync_local

class HelperTests(unittest.TestCase):
    setUp=test_tracker.TrackerTests.setUp
    tearDown=test_tracker.TrackerTests.tearDown
    def test_news_prioritizes_large_moves_and_merges_share_classes(self):
        moves=[{'ticker':'GOOG','percent':-11},{'ticker':'GOOGL','percent':-12},{'ticker':'SMALL','percent':1}]
        with patch('historical_prices.daily_movement',return_value={'movers':moves,'dollar_movers':moves}):
            priority=ai_tools.news_priorities(self.c,{})
        self.assertEqual(len(priority),2)
        self.assertEqual(priority[0]['tickers'],['GOOG','GOOGL'])
        self.assertEqual(priority[1]['company'],'SMALL')

    def client(self):
        client=dashboard.app.test_client();client.get('/')
        with client.session_transaction() as s:self.csrf=s['csrf']
        return client
    def answer(self,data):return Mock(ok=True,json=lambda:{'status':'completed','usage':{'input_tokens':120,'output_tokens':40,'input_tokens_details':{'cached_tokens':10}},'output':[{'type':'message','content':[{'type':'output_text','text':json.dumps(data)}]}]})
    def test_web_search_requires_retrieved_sources(self):
        schema=llm_client.object_schema({'stories':{'type':'array','items':llm_client.object_schema({'url':llm_client.text_schema()})}})
        response=self.answer({'stories':[{'url':'https://issuer.example/news'}]})
        with patch.dict(os.environ,{'OPENAI_API_KEY':'test'}),patch('llm_client.requests.post',return_value=response):
            with self.assertRaises(RuntimeError):llm_client.request_json(self.root/'finance.db','web',{},'rules',schema,web_search=True)
        body=response.json();body['output'].append({'type':'web_search_call','action':{'sources':[{'url':'https://issuer.example/news','title':'Issuer'}]}})
        response.json=lambda:body
        with patch.dict(os.environ,{'OPENAI_API_KEY':'test'}),patch('llm_client.requests.post',return_value=response) as post:
            result=llm_client.request_json(self.root/'finance.db','web',{},'rules',schema,web_search=True)
            self.assertEqual(post.call_args[1]['json']['tools'],[{'type':'web_search'}])
            self.assertIn('https://issuer.example/news',result['web_sources'])

    def test_client_exact_cache_and_usage(self):
        schema=llm_client.object_schema({'answer':llm_client.text_schema()})
        with patch.dict(os.environ,{'OPENAI_API_KEY':'test'}),patch.object(llm_client.requests,'post',return_value=self.answer({'answer':'A'})) as post:
            first=llm_client.request_json(self.root/'finance.db','test',{'x':1},'rules',schema)
            second=llm_client.request_json(self.root/'finance.db','test',{'x':1},'rules',schema)
            self.assertEqual(post.call_count,1);self.assertFalse(first['cache_hit']);self.assertTrue(second['cache_hit'])
            self.assertEqual(first['usage']['input_tokens'],120)
            llm_client.request_json(self.root/'finance.db','test',{'x':2},'rules',schema)
            self.assertEqual(post.call_count,2)
        self.assertEqual(self.c.execute('SELECT count(*) FROM llm_usage').fetchone()[0],2)
    def test_reject_fabricated_source_and_release_lock(self):
        schema=llm_client.object_schema({'source':{'type':'string','enum':['0']}})
        with patch.dict(os.environ,{'OPENAI_API_KEY':'test'}),patch.object(llm_client.requests,'post',return_value=self.answer({'source':'invented'})):
            with self.assertRaises(RuntimeError):llm_client.request_json(self.root/'finance.db','test',{},'rules',schema)
        self.assertEqual(len(llm_client._active),0)
        self.assertEqual(self.c.execute('SELECT count(*) FROM llm_cache').fetchone()[0],0)
    def test_question_grounded_topic_and_csrf(self):
        client=self.client()
        form={'csrf':self.csrf,'month':'2026-09','topic':'spending','question':'Why is dining so high?'}
        with patch.object(ai_tools.llm_client,'request_json',return_value={'data':{'answer':'Example','caveat':'Recorded data only','evidence_ids':['2026-09']},'usage':{},'created':'2026-09-15','model':'test'}) as call:
            self.assertEqual(client.post('/ai-tools/question',data={**form,'csrf':''}).status_code,403)
            r=client.post('/ai-tools/question',data=form);self.assertEqual(r.status_code,200)
            payload=call.call_args.args[2];self.assertEqual(len([k for k in payload['facts'] if k.startswith('2026-')]),4);self.assertNotIn('portfolio',payload['facts'])
            self.assertIn('2026-09',r.json['evidence'])
    def test_payment_only_sends_edited_note_and_never_applies(self):
        client=self.client()
        sync_local.upsert(self.c,{'transaction_id':'secret-receipt','account_id':'secret-account','date':'2026-09-08','amount':-60,'name':'Private Sender "Colorado"'},{'secret-account':'Venmo'});self.c.commit()
        result={'data':{'category':'Personal / other','reason':'Travel','month_guidance':'Confirm spending month'},'usage':{},'created':'2026-09-15','model':'test'}
        with patch.object(ai_tools.llm_client,'request_json',return_value=result) as call:
            r=client.post('/ai-tools/payment',data={'csrf':self.csrf,'receipt':'secret-receipt','note':'Colorado trip repayment'})
            self.assertEqual(r.status_code,200);payload=call.call_args.args[2]
            self.assertEqual(payload['note'],'Colorado trip repayment')
            for private in ('secret-receipt','secret-account','Private Sender'):self.assertNotIn(private,json.dumps(payload))
        self.assertEqual(self.c.execute('SELECT count(*) FROM category_reimbursements').fetchone()[0],0)
        self.c.execute("INSERT INTO category_reimbursements VALUES('secret-receipt','Personal / other','2026-08')");self.c.commit()
        self.assertEqual(client.post('/ai-tools/payment',data={'csrf':self.csrf,'receipt':'secret-receipt','note':'Travel'}).status_code,409)
    def test_news_sources_are_local_and_stale_articles_excluded(self):
        client=self.client();now=datetime.now(timezone.utc).timestamp()
        self.c.execute('CREATE TABLE investment_news(source TEXT PRIMARY KEY,checked TEXT,data TEXT,error TEXT)')
        articles=[{'title':'Rates update','url':'https://example.com/current','published':'Today','stamp':now,'source':'Fed'},{'title':'Old news','url':'https://example.com/old','published':'Old','stamp':now-20*86400,'source':'Fed'}]
        self.c.execute('INSERT INTO investment_news VALUES(?,?,?,?)',('Fed','today',json.dumps(articles),''));self.c.commit()
        payload,sources=ai_tools.news_context(self.c)
        self.assertEqual(len(sources),1);self.assertNotIn('net_value',payload['portfolio'])
        self.assertNotIn('url',payload['headlines']['0'])
    def test_new_pages_do_not_call_llm(self):
        with patch.object(llm_client.requests,'post') as post:
            c=self.client();r=c.get('/investments/');self.assertEqual(r.status_code,200)
            self.assertIn(b'Find relevant news',r.data);self.assertIn(b'Ask AI',r.data)
            post.assert_not_called()
