import copy,json,os,sqlite3,unittest
from unittest.mock import patch,Mock
import test_tracker,dashboard,ai_review as ai,investment_data,sync_local

class AIReviewTests(unittest.TestCase):
    setUp=test_tracker.TrackerTests.setUp
    tearDown=test_tracker.TrackerTests.tearDown
    def sample(self):
        item={'title':'Reconcile income','assessment':'Income may be incomplete.','action':'Check deposits.','confidence':'Recorded wages only.','evidence_ids':['month_2026-09'],'steps':['Check deposits.'],'scenario':{'ticker':'','target_percent':''}}
        return {'summary':'Test review','strengths':['Savings'],'unknowns':['Debt unknown'],'spending':[item],'investments':[],'accounts':[]}
    def response(self,data):return Mock(ok=True,json=lambda:{'status':'completed','output':[{'type':'message','content':[{'type':'output_text','text':json.dumps(data)}]}]})
    def run_review(self,response):
        self.c.commit();ai._lock.acquire()
        with patch.dict(os.environ,{'OPENAI_API_KEY':'unit-test-only'}),patch.object(ai.requests,'post',return_value=response) as post:
            ai.generate(self.root/'finance.db','2026-09')
        return post
    def test_payload_omits_identifiers_and_messages(self):
        sync_local.upsert(self.c,{'transaction_id':'SECRET_TX','account_id':'SECRET_ACCOUNT','date':'2026-09-01','amount':100,'name':'PRIVATE_PAYMENT_MESSAGE'},{'SECRET_ACCOUNT':'PRIVATE_ACCOUNT_NAME'})
        investment_data.init(self.c)
        data={'accounts':[{'account_id':'PRIVATE_INVESTMENT_ID','name':'PRIVATE_PERSON_NAME','mask':'SECRET_MASK','type':'investment','subtype':'401k'}],'holdings':[],'securities':[]}
        self.c.execute('INSERT INTO investment_snapshots VALUES(?,?,?,?,?)',('SECRET_ITEM','PROVIDER_NAME',json.dumps(data),'2026-09-15',''))
        payload=json.dumps(ai.snapshot(self.c,'2026-09'))
        for value in ('SECRET_TX','SECRET_ACCOUNT','PRIVATE_PAYMENT_MESSAGE','PRIVATE_ACCOUNT_NAME','PRIVATE_INVESTMENT_ID','PRIVATE_PERSON_NAME','SECRET_MASK','SECRET_ITEM','PROVIDER_NAME'):self.assertNotIn(value,payload)
        self.assertIn('401k',payload)
    def test_success_cached_and_failure_preserves_previous(self):
        post=self.run_review(self.response(self.sample()))
        body=post.call_args.kwargs['json'];self.assertFalse(body['store']);self.assertEqual(body['text']['format']['type'],'json_schema')
        row=self.c.execute('SELECT data FROM ai_reviews').fetchone();self.assertEqual(json.loads(row[0])['summary'],'Test review')
        self.c.execute("INSERT INTO ai_review_profile VALUES(1,'Changed context to invalidate cache')");self.c.commit()
        self.run_review(Mock(ok=False,status_code=429))
        row=self.c.execute('SELECT data,error FROM ai_reviews').fetchone();self.assertEqual(json.loads(row[0])['summary'],'Test review');self.assertIn('quota',row[1])
        self.assertFalse(ai._lock.locked())
    def test_invalid_evidence_and_incomplete_output_rejected(self):
        sample=self.sample();sample['spending'][0]['evidence_ids']=['fabricated_fact']
        self.run_review(self.response(sample))
        self.assertIsNone(self.c.execute('SELECT data FROM ai_reviews').fetchone()[0])
        self.run_review(Mock(ok=True,json=lambda:{'status':'incomplete','output':[]}))
        self.assertIsNone(self.c.execute('SELECT data FROM ai_reviews').fetchone()[0])
    def test_no_requests_on_page_load_and_stale_context(self):
        self.run_review(self.response(self.sample()))
        self.assertFalse(ai.state(self.c,'2026-09')['stale'])
        self.c.execute("INSERT INTO ai_review_profile VALUES(1,'Saving for a house')");self.c.commit()
        self.assertTrue(ai.state(self.c,'2026-09')['stale'])
        with patch.object(ai.requests,'post') as post:
            client=dashboard.app.test_client()
            for path in ['/','/investments/']:
                r=client.get(path);self.assertEqual(r.status_code,200);self.assertIn(b'Refresh AI review',r.data)
            post.assert_not_called()
    def test_refresh_csrf_validation_and_deduplication(self):
        client=dashboard.app.test_client();client.get('/')
        self.assertEqual(client.post('/ai-review/refresh',data={'month':'2026-09'}).status_code,403)
        with client.session_transaction() as s:csrf=s['csrf']
        self.assertEqual(client.post('/ai-review/refresh',data={'month':'garbage','csrf':csrf}).status_code,400)
        with patch.dict(os.environ,{'OPENAI_API_KEY':'unit-test-only'}),patch.object(ai.threading,'Thread') as thread:
            try:
                for _ in range(2):self.assertEqual(client.post('/ai-review/refresh',data={'month':'2026-09','csrf':csrf}).status_code,202)
                self.assertEqual(thread.call_count,1)
            finally:ai._lock.release()
