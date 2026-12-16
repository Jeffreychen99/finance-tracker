import os
os.environ.setdefault('PLAID_CLIENT_ID', 'test')
os.environ.setdefault('PLAID_SECRET', 'test')
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import plaid_store as store
import sync_local as sync
import dashboard
import connect_plaid as link
import classification_jobs,historical_prices,local_backups,fund_allocations

class TrackerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.patches = [patch.object(fund_allocations,'start'),patch.object(local_backups,'start'),patch.object(historical_prices,'refresh'),patch.object(historical_prices,'start'),patch.object(classification_jobs,'start'),patch.object(store,'STATE',self.root), patch.object(sync,'STATE',self.root), patch.object(sync,'DB',self.root/'finance.db'),patch.object(sync,'RULES_FILE',self.root/'rules.json'),patch.object(dashboard,'DB',self.root/'finance.db')]
        for p in self.patches: p.start()
        self.c = sqlite3.connect(self.root/'finance.db')
        sync.init(self.c); self.c.commit()
    def tearDown(self):
        self.c.close()
        for p in reversed(self.patches): p.stop()
        self.tmp.cleanup()
    def item(self, ident):
        return {'item_id':ident,'access_token':'token-'+ident,'institution':{'name':ident}}
    def fake(self, path, payload):
        ident=payload['access_token'][6:]
        if path=='/accounts/get': return {'accounts':[{'account_id':ident,'name':'Checking'}]}
        return {'added':[{'transaction_id':'tx-'+ident,'account_id':ident,'date':'2026-09-01','amount':10}], 'next_cursor':'cursor-'+ident,'has_more':False}
    def test_own_brokerage_transfers(self):
        (self.root/'rules.json').write_text(json.dumps({'own_brokerage_transfers':[{'name':'Example A','aliases':['EXAMPLE BROKER','ExampleBroker']},{'name':'Sample','aliases':['SAMPLE']}]}))
        for category,sub in [('TRANSFER_OUT','TRANSFER_OUT_INVESTMENT_AND_RETIREMENT_FUNDS'),('TRANSFER_IN','TRANSFER_IN_INVESTMENT_AND_RETIREMENT_FUNDS')]:
            for description in ['EXAMPLE BROKER TRANSFER','Instant Payment; ExampleBroker Payment Request','SAMPLE transfer']:
                self.assertEqual(sync.classify_exclusion('',description,category,sub)[0],1)
        for description,category,sub in [('Example Broker fee','BANK_FEES','BANK_FEES_OTHER_BANK_FEES')]:
            self.assertEqual(sync.classify_exclusion('',description,category,sub)[0],0)
        tx={'transaction_id':'jan-transfer','account_id':'checking','date':'2026-01-02','amount':100,'name':'EXAMPLE BROKER TRANSFER','personal_finance_category':{'primary':'TRANSFER_OUT','detailed':'TRANSFER_OUT_INVESTMENT_AND_RETIREMENT_FUNDS'}}
        sync.upsert(self.c,tx,{'checking':'Example Bank'})
        self.c.execute('UPDATE transactions SET excluded=0')
        sync.reclassify_all(self.c);self.c.commit()
        self.assertEqual(self.c.execute('SELECT excluded FROM transactions').fetchone()[0],1)
        self.assertEqual(self.c.execute('SELECT COALESCE(sum(amount),0) FROM transactions WHERE amount>0 AND excluded=0').fetchone()[0],0)

    def test_legacy_preserved_when_adding(self):
        (self.root/'plaid_item.json').write_text(json.dumps(self.item('bofa')))
        store.save_item(self.item('venmo'))
        self.assertEqual([i['item_id'] for i in store.items()],['bofa','venmo'])
        self.assertEqual((self.root/'plaid_items.json').stat().st_mode & 0o777,0o600)
    def test_independent_cursors_and_idempotency(self):
        with patch.object(sync,'post',side_effect=self.fake):
            for ident in ['bofa','venmo','bofa']: sync.sync_item(self.c,self.item(ident))
        self.assertEqual(self.c.execute('SELECT count(*) FROM transactions').fetchone()[0],2)
        self.assertEqual(dict(self.c.execute('SELECT item_id,cursor FROM sync_state')),{'bofa':'cursor-bofa','venmo':'cursor-venmo'})
    def test_legacy_cursor_migration(self):
        (self.root/'plaid_item.json').write_text(json.dumps(self.item('bofa')))
        (self.root/'cursor.json').write_text(json.dumps({'cursor':'legacy'}))
        with patch.object(sync,'post',side_effect=self.fake) as api:
            sync.sync_item(self.c,self.item('bofa'))
        self.assertEqual(api.call_args_list[1].args[1]['cursor'],'legacy')
        self.assertEqual(json.loads((self.root/'cursor.json').read_text())['cursor'],'legacy')
    def test_rollback_keeps_cursor_and_rows(self):
        with patch.object(sync,'post',side_effect=self.fake),patch.object(sync,'upsert',side_effect=sqlite3.IntegrityError):
            with self.assertRaises(sqlite3.IntegrityError): sync.sync_item(self.c,self.item('bofa'))
        self.assertEqual(self.c.execute('SELECT count(*) FROM sync_state').fetchone()[0],0)
        self.assertEqual(self.c.execute('SELECT count(*) FROM transactions').fetchone()[0],0)
    def test_failure_does_not_block_other_institutions(self):
        for ident in ['bofa','venmo']: store.save_item(self.item(ident))
        def fake(path,payload):
            if payload['access_token']=='token-bofa': raise RuntimeError('ITEM_LOGIN_REQUIRED')
            return self.fake(path,payload)
        with patch.object(sync,'post',side_effect=fake): sync.main()
        self.assertEqual(self.c.execute("SELECT error FROM sync_state WHERE item_id='bofa'").fetchone()[0],'ITEM_LOGIN_REQUIRED')
        self.assertEqual(self.c.execute("SELECT cursor FROM sync_state WHERE item_id='venmo'").fetchone()[0],'cursor-venmo')
    def test_pagination_restart(self):
        pages=[{'added':[{'transaction_id':'discard','account_id':'bofa'}],'next_cursor':'partial','has_more':True},RuntimeError('TRANSACTIONS_SYNC_MUTATION_DURING_PAGINATION'),{'added':[],'next_cursor':'done','has_more':False}]
        def fake(path,payload):
            if path=='/accounts/get': return {'accounts':[]}
            result=pages.pop(0)
            if isinstance(result,Exception): raise result
            return result
        with patch.object(sync,'post',side_effect=fake): sync.sync_item(self.c,self.item('bofa'))
        self.assertEqual(self.c.execute('SELECT count(*) FROM transactions').fetchone()[0],0)
        self.assertEqual(self.c.execute('SELECT cursor FROM sync_state').fetchone()[0],'done')
    def test_dashboard_filter_and_connection_page(self):
        with patch.object(sync,'post',side_effect=self.fake):
            for ident in ['bofa','venmo']: sync.sync_item(self.c,self.item(ident))
        client=dashboard.app.test_client()
        page=client.get('/?account=venmo').get_data(as_text=True)
        self.assertIn('$10.00',page)
        self.assertRegex(page,r'data-explain="spend"[^>]*>\$10\.00</button>')
        self.assertEqual(client.get('/connections/').status_code,200)
        self.assertEqual(client.post('/connections/link-token',json={}).status_code,403)
    def test_modified_and_removed_transactions(self):
        with patch.object(sync,'post',side_effect=self.fake): sync.sync_item(self.c,self.item('bofa'))
        def modified(path,payload):
            if path=='/accounts/get': return {'accounts':[{'account_id':'bofa'}]}
            return {'modified':[{'transaction_id':'tx-bofa','account_id':'bofa','amount':25}], 'next_cursor':'modified','has_more':False}
        with patch.object(sync,'post',side_effect=modified): sync.sync_item(self.c,self.item('bofa'))
        self.assertEqual(self.c.execute('SELECT amount FROM transactions').fetchone()[0],25)
        def removed(path,payload):
            if path=='/accounts/get': return {'accounts':[]}
            return {'removed':[{'transaction_id':'tx-bofa'}], 'next_cursor':'removed','has_more':False}
        with patch.object(sync,'post',side_effect=removed): sync.sync_item(self.c,self.item('bofa'))
        self.assertEqual(self.c.execute('SELECT count(*) FROM transactions').fetchone()[0],0)
    def test_exchange_keeps_existing_connection_and_survives_lookup_failure(self):
        store.save_item(self.item('bofa'))
        client=dashboard.app.test_client()
        client.get('/connections/')
        with client.session_transaction() as sess:
            csrf=sess['csrf'];sess['link_active']=True;sess['link_item_id']=None
        with patch.object(link,'post',side_effect=[{'item_id':'venmo','access_token':'token-venmo'},RuntimeError('LOOKUP_FAILED')]):
            response=client.post('/connections/exchange',json={'public_token':'public','item_id':None},headers={'X-CSRF-Token':csrf})
        self.assertEqual(response.status_code,200)
        self.assertEqual({i['item_id'] for i in store.items()},{'bofa','venmo'})

    def test_reconnect_retains_token_and_cursor(self):
        store.save_item(self.item('bofa'))
        client=dashboard.app.test_client()
        client.get('/connections/')
        with client.session_transaction() as sess: csrf=sess['csrf']
        with patch.object(link,'post',return_value={'link_token':'link-test'}) as api:
            r=client.post('/connections/link-token',json={'item_id':'bofa'},headers={'X-CSRF-Token':csrf})
            self.assertEqual(r.status_code,200)
            self.assertEqual(api.call_args.args[1]['access_token'],'token-bofa')
            self.assertNotIn('products',api.call_args.args[1])
            self.assertEqual(client.post('/connections/exchange',json={'item_id':'bofa'},headers={'X-CSRF-Token':csrf}).status_code,200)
            self.assertEqual(api.call_count,1)
        self.assertEqual(store.items()[0]['access_token'],'token-bofa')

if __name__=='__main__': unittest.main()
