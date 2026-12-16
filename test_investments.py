import json,unittest
from unittest.mock import patch,Mock
import test_tracker,dashboard,investment_data as data,investment_news as news,connect_plaid

class InvestmentTests(unittest.TestCase):
    setUp=test_tracker.TrackerTests.setUp
    tearDown=test_tracker.TrackerTests.tearDown
    def sample(self):
        return {'accounts':[{'account_id':'a','name':'Brokerage','mask':'1234'}], 'securities':[{'security_id':'s','name':'S&P 500 Index Fund','type':'etf'},{'security_id':'c','name':'Cash','type':'cash'}], 'holdings':[{'account_id':'a','security_id':'s','institution_value':800,'iso_currency_code':'USD'},{'account_id':'a','security_id':'c','institution_value':200,'iso_currency_code':'USD'},{'account_id':'a','security_id':'s','institution_value':500,'iso_currency_code':'EUR'}]}
    def seed(self):
        data.init(self.c)
        self.c.execute('INSERT INTO investment_snapshots VALUES(?,?,?,?,?)',('i','Schwab',json.dumps(self.sample()),'2026-09-14',''))
        self.c.commit()
    def test_currency_classification_and_overrides(self):
        self.seed();r=data.report(self.c)
        self.assertEqual(r['net'],1000);self.assertEqual(r['themes']['sp']['value'],800)
        self.assertEqual(r['exposures']['sector'][0],('Unmapped remainder',800))
        self.assertEqual(data.report(self.c,'EUR')['net'],500)
        self.assertEqual(data.classification({'type':'etf','name':'Inverse S&P 500 3x'})['sp'],None)
        self.c.execute('INSERT INTO investment_labels VALUES(?,?)',('i:s',json.dumps({'sp':20,'source':'Your saved estimate'})))
        self.assertEqual(data.report(self.c)['themes']['sp']['value'],160)
    def test_regions_use_issuer_country_and_keep_unmapped_holdings_separate(self):
        snapshot = self.sample()
        snapshot["securities"] += [
            {"security_id": "e", "ticker_symbol": "EURCO", "type": "equity"},
            {"security_id": "j", "ticker_symbol": "JPCO", "type": "equity"},
            {"security_id": "u", "ticker_symbol": "UNK", "type": "equity"},
        ]
        for security in ("e", "j", "u"):
            snapshot["holdings"].append({
                "account_id": "a", "security_id": security,
                "institution_value": 100, "iso_currency_code": "USD",
            })
        self.seed()
        self.c.execute("UPDATE investment_snapshots SET data=?", (json.dumps(snapshot),))
        from investment_regions import init
        init(self.c)
        self.c.executemany("INSERT INTO investment_countries VALUES(?,?,?,?)", [
            ("EURCO", " Germany ", "https://example.com/e", ""),
            ("JPCO", "Japan", "https://example.com/j", ""),
        ])
        result = data.report(self.c)
        self.assertEqual(dict(result["exposures"]["region"]), {
            "US": 800, "Not applicable": 200, "EMEA": 100, "Japan": 100, "Unknown": 100,
        })
        self.assertEqual(sum(dict(result["exposures"]["region"]).values()), result["gross"])

    def test_account_grouping_and_price_movement_excludes_added_capital(self):
        self.seed()
        snapshot=self.sample()
        snapshot['securities'][0].update(type='equity',sector='Health Technology',industry='Major Pharmaceuticals')
        stock=snapshot['holdings'][0]
        stock.update(institution_price=100,quantity=8,institution_price_as_of='2026-09-14')
        data.remember_prices(self.c,'i',snapshot)
        stock.update(institution_price=110,quantity=10,institution_value=1100,institution_price_as_of='2026-09-15')
        self.c.execute('UPDATE investment_snapshots SET data=?',(json.dumps(snapshot),))
        result=data.report(self.c)
        self.assertEqual(result['accounts'][0]['value'],1300)
        self.assertEqual(result['movement']['value'],100) # Not the $300 balance increase.
        self.assertEqual(result['movement']['covered'],1100)
        self.assertEqual(result['grouped']['industry'][-1],('Cash',200))
        self.assertIn(('Healthcare',1100),result['grouped']['industry'])
        self.assertEqual(data.broad_group('Medical Specialties'),'Healthcare')
        self.c.execute("UPDATE investment_snapshots SET error='FETCH_FAILED'")
        self.assertEqual(data.report(self.c)['movement']['covered'],0)

    def test_descriptive_account_names(self):
        self.assertEqual(data.account_display('Charles Schwab',{'name':'Contributory','subtype':'ira'}),'Schwab · Contributory IRA')
        self.assertEqual(data.account_display('Charles Schwab',{'name':'Designated Beneficiary JT','subtype':'brokerage'}),'Schwab · Joint brokerage')
        self.assertEqual(data.account_display('Fidelity',{'name':'EXAMPLE, INC. 401(K) PLAN & TRUST','subtype':'401k'}),'Fidelity · Example · 401(k)')
        self.seed();page=dashboard.app.test_client().get('/investments/').get_data(as_text=True)
        self.assertIn('data-explain="portfolio"',page)
        self.assertNotIn('Gross position value · before offsetting shorts',page)

    def test_failed_sync_preserves_success_snapshot(self):
        self.seed()
        item={'item_id':'i','access_token':'private','institution':{'name':'Schwab'}}
        with patch.object(data,'items',return_value=[item]),patch.object(data,'post',side_effect=RuntimeError('Plaid ADDITIONAL_CONSENT_REQUIRED')):
            data.sync(dashboard.DB)
        self.assertEqual(data.report(self.c)['net'],1000)
        self.assertEqual(data.report(self.c)['statuses'][0]['error'],'ADDITIONAL_CONSENT_REQUIRED')
        with patch.object(data,'items',return_value=[item]),patch.object(data,'post',side_effect=[{'item':{'consented_products':['investments']}},{'accounts':[],'holdings':[],'securities':[]}]):data.sync(dashboard.DB)
        self.assertEqual(data.report(self.c)['net'],0)
    def test_page_and_consent(self):
        self.seed();client=dashboard.app.test_client();response=client.get('/investments/')
        self.assertEqual(response.status_code,200)
        self.assertIn('Unmapped remainder',response.get_data(as_text=True))
        with client.session_transaction() as sess:csrf=sess['csrf']
        item={'item_id':'i','access_token':'private','institution':{'name':'Schwab'}}
        with patch.object(connect_plaid,'items',return_value=[item]),patch.object(connect_plaid,'post',return_value={'link_token':'link'}) as api:
            self.assertEqual(client.post('/connections/link-token',json={'item_id':'i','product':'investments'},headers={'X-CSRF-Token':csrf}).status_code,200)
            payload=api.call_args.args[1]
            self.assertEqual(payload['additional_consented_products'],['investments']);self.assertNotIn('products',payload)
        self.assertEqual(client.post('/investments/refresh').status_code,403)
        self.assertEqual(client.post('/investments/classification',data={'csrf':csrf,'key':'i:s','asset':'Equity','region':'US','sector':'Unknown','industry':'Unknown','sp':'nan'}).status_code,400)
        page=client.get('/').get_data(as_text=True)
        self.assertNotIn('id="action-required"',page)
        self.assertNotIn('aria-label="Suggested trip"',page)
    def test_upgrade_checks_holdings_before_success(self):
        import plaid_store
        item={'item_id':'i','access_token':'private','institution':{'name':'IBKR'},'products':['transactions']}
        plaid_store.save_item(item)
        client=dashboard.app.test_client();client.get('/connections/')
        with client.session_transaction() as sess:
            csrf=sess['csrf'];sess['link_active']=True;sess['link_item_id']='i';sess['link_product']='investments'
        with patch.object(connect_plaid,'post',side_effect=RuntimeError('Plaid ADDITIONAL_CONSENT_REQUIRED')):
            response=client.post('/connections/exchange',json={'item_id':'i'},headers={'X-CSRF-Token':csrf})
        self.assertEqual(response.status_code,409)
        self.assertEqual(response.json['code'],'ADDITIONAL_CONSENT_REQUIRED')
        self.assertEqual(plaid_store.items()[0]['products'],['transactions'])
        with client.session_transaction() as sess:
            sess['link_active']=True;sess['link_item_id']='i';sess['link_product']='investments'
        with patch.object(connect_plaid,'post',return_value=self.sample()):
            response=client.post('/connections/exchange',json={'item_id':'i'},headers={'X-CSRF-Token':csrf})
        self.assertEqual(response.status_code,200)
        self.assertIn('investments',plaid_store.items()[0]['products'])

    def test_news_cache_failure_retains_old_headlines(self):
        response=Mock();response.content=b'<rss><channel><item><title>Rates update</title><link>https://www.federalreserve.gov/example</link><pubDate>Mon, 14 Sep 2026 12:00:00 GMT</pubDate></item></channel></rss>'
        with patch.object(news.requests,'get',return_value=response) as fetch:
            headlines,_=news.read(self.c)
            self.assertTrue(headlines)
            calls=fetch.call_count;news.read(self.c);self.assertEqual(fetch.call_count,calls)
        with patch.object(news.requests,'get',side_effect=news.requests.ConnectionError):
            headlines,status=news.read(self.c,force=True)
            self.assertTrue(headlines);self.assertTrue(all(row[3] for row in status))

    def test_business_areas_keep_totals_and_group_small_positions(self):
        def holding(ticker,value,sector,industry):return {'ticker':ticker,'value':value,'label':{'sector':sector,'industry':industry}}
        holdings=[holding('NVDA',600,'Electronic Technology','Semiconductors'),holding('PANW',200,'Technology Services','Packaged Software'),holding('VRT',180,'Electronic Technology','Electronic Production Equipment'),holding('small',5,'Utilities','Utilities'),holding('cash',5,'Cash','Cash'),holding('unknown',10,'Unknown','Unknown')]
        rows,other=data.business_breakdown(holdings,1000)
        self.assertEqual(sum(v for _,v in rows),1000)
        self.assertIn(('Semiconductors',600),rows)
        self.assertIn(('Cybersecurity',200),rows)
        self.assertIn(('AI & data-center infrastructure',180),rows)
        self.assertIn(('Other',5),rows)
        self.assertEqual(rows[-1],('Cash',5))
        self.assertIn(('Unknown',10),rows)

    def test_movement_does_not_mix_price_intervals(self):
        self.seed();snapshot=self.sample()
        snapshot['securities'][0].update(type='equity',ticker_symbol='TEST')
        stock=snapshot['holdings'][0]
        stock.update(institution_price=100,quantity=8,institution_price_as_of='2026-09-14')
        data.remember_prices(self.c,'i',snapshot)
        stock.update(institution_price=110,institution_value=880,institution_price_as_of='2026-09-15')
        self.c.execute('UPDATE investment_snapshots SET data=?',(json.dumps(snapshot),))
        data.remember_prices(self.c,'j',snapshot)
        stock.update(institution_price=120,institution_value=960,institution_price_as_of='2026-09-16')
        self.c.execute('INSERT INTO investment_snapshots VALUES(?,?,?,?,?)',('j','Second',json.dumps(snapshot),'2026-09-16',''))
        result=data.report(self.c)['movement']
        self.assertEqual(result['dates'],[('2026-09-15','2026-09-16')])
        self.assertEqual(result['covered'],960)
        self.assertEqual(result['value'],80)
        self.assertEqual(len(result['movers']),1)

if __name__=='__main__':unittest.main()
