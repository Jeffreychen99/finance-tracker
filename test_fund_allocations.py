import json,sqlite3,unittest
from datetime import date
import fund_allocations as f

class FundAllocationsTests(unittest.TestCase):
 def setUp(self):
  self.c=sqlite3.connect(':memory:');f.init(self.c)
  self.c.execute('CREATE TABLE fund_components(ticker TEXT,data TEXT)')
  self.fund={'ticker':'FUND','type':'etf','value':1000,'label':{'sector':'Fund look-through unknown','industry':'Fund look-through unknown'}}
  self.stock={'ticker':'AAA','type':'equity','value':100,'label':{'sector':'Technology','industry':'Semiconductors'}}
 def tearDown(self):self.c.close()
 def test_partial_components_not_scaled(self):
  self.c.execute('INSERT INTO fund_components VALUES(?,?)',('FUND',json.dumps([{'ticker':'AAA','weight':.4},{'ticker':'BBB','weight':.2}])))
  rows,_,gaps,_=f.breakdown(self.c,[self.fund,self.stock],1100)
  self.assertEqual(dict(rows)['Semiconductors'],500)
  self.assertEqual(gaps[0]['value'],600)
  self.assertAlmostEqual(sum(dict(rows).values()),1100)
 def test_issuer_weights_preferred_and_remainder_preserved(self):
  item={'weights':[{'category':'Broad technology','percent':'60'},{'category':'Government bonds','percent':'30'}],'url':'https://www.ssga.com/factsheet','as_of':date.today().isoformat()}
  self.c.execute('INSERT INTO fund_allocations VALUES(?,?,?,?)',('FUND',json.dumps(item),'',''))
  self.c.execute('INSERT INTO fund_components VALUES(?,?)',('FUND',json.dumps([{'ticker':'AAA','weight':1}])))
  rows,_,gaps,sources=f.breakdown(self.c,[self.fund,self.stock],1100)
  self.assertEqual(dict(rows)['Broad technology'],600)
  self.assertAlmostEqual(gaps[0]['value'],100)
  self.assertAlmostEqual(sum(dict(rows).values()),1100)
  self.assertEqual(sources[0]['ticker'],'FUND')
 def test_reject_unverified_and_invalid_weights(self):
  item={'weights':[{'category':'Broad technology','percent':'60'}],'url':'https://www.ssga.com/factsheet','as_of':date.today().isoformat()}
  self.assertTrue(f.valid(item,{item['url']:True}))
  self.assertFalse(f.valid(item,{}))
  for weight in ('NaN','-1','101'):
   item['weights'][0]['percent']=weight
   self.assertFalse(f.valid(item,{item['url']:True}))
 def test_direct_table_uses_fund_not_index(self):
  import issuer_allocations,html
  table={'asOfDateSimple':'Sep 18 2026','attrArray':[{'name':{'value':'Information Technology'},'weight':{'value':'30%'}},{'name':{'value':'Treasury'},'weight':{'value':'60%'}}]}
  raw='<input id="fund-sector-breakdown" value="'+html.escape(json.dumps(table),quote=True)+'">'
  data=issuer_allocations.parse(raw,'TEST','https://www.ssga.com/test')
  self.assertEqual(data['as_of'],'2026-09-18')
  self.assertEqual(sum(float(x['percent']) for x in data['weights']),90)
  self.assertEqual(data['weights'][1]['category'],'Government bonds')
 def test_failed_refresh_retains_good_allocation_and_monthly_cache(self):
  import tempfile,os
  from unittest.mock import patch
  with tempfile.TemporaryDirectory() as tmp:
   db=os.path.join(tmp,'funds.db')
   saved={'weights':[{'category':'Broad technology','percent':'80'}],'url':'https://www.ssga.com/factsheet','as_of':date.today().isoformat()}
   with sqlite3.connect(db) as c:
    f.init(c);c.execute('INSERT INTO fund_allocations VALUES(?,?,?,?)',('FUND',json.dumps(saved),date.today().isoformat(),''))
   holding=dict(self.fund,name='Public fund')
   with patch('investment_data.report',return_value={'holdings':[holding]}),patch.dict(os.environ,{'OPENAI_API_KEY':'test'}),patch('llm_client.request_json',side_effect=RuntimeError('Unavailable')) as call:
    f.refresh(db);self.assertEqual(call.call_count,0)
    f.refresh(db,force=True);self.assertEqual(call.call_count,1)
   with sqlite3.connect(db) as c:self.assertEqual(json.loads(c.execute('SELECT data FROM fund_allocations').fetchone()[0]),saved)

 def test_contributors_reconcile_direct_fund_and_unmapped_values(self):
  from business_hierarchy import build
  self.c.execute('INSERT INTO fund_components VALUES(?,?)',('FUND',json.dumps([{'ticker':'AAA','weight':.4}])))
  contributors={}
  rows,other,gaps,_=f.breakdown(self.c,[self.fund,self.stock,dict(self.stock,value=50)],1150,contributors)
  groups=build([r for r in rows if r[0]!='Other']+other,gaps,contributors)
  for group in groups:
   for child in group['children']:
    self.assertAlmostEqual(sum(a['value'] for a in child['assets']),child['value'])
  tech=next(g for g in groups if g['name']=='Technology')['children'][0]
  self.assertEqual([(a['via'],a['value']) for a in tech['assets']],[('FUND',400),('',150)])
 def test_issuer_sector_contribution_is_fund_portion_not_invented_stocks(self):
  item={'weights':[{'category':'Broad technology','percent':'60'}],'url':'https://www.ssga.com/factsheet','as_of':date.today().isoformat()}
  self.c.execute('INSERT INTO fund_allocations VALUES(?,?,?,?)',('FUND',json.dumps(item),'',''))
  contributors={};f.breakdown(self.c,[self.fund],1000,contributors)
  asset=list(contributors['Broad technology'].values())[0]
  self.assertEqual((asset['ticker'],asset['value'],asset['via']),('FUND',600,''))
  self.assertEqual(sum(a['value'] for a in contributors['Unmapped remainder'].values()),400)
