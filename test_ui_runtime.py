import sqlite3,tempfile,unittest
from pathlib import Path
from ui_runtime import Assets,revision
from number_details import explanation
import sync_local,reimbursements,budget

class NumberExplanationTests(unittest.TestCase):
 def setUp(self):
  self.c=sqlite3.connect(':memory:');sync_local.init(self.c)
  for ident,amount,cat,sub,account in [('wages',-1000,'INCOME','INCOME_WAGES','a'),('dinner',100,'FOOD_AND_DRINK','FOOD_AND_DRINK_RESTAURANT','a'),('bus',50,'TRANSPORTATION','TRANSPORTATION_PUBLIC_TRANSIT','b')]:
   sync_local.upsert(self.c,dict(transaction_id=ident,date='2026-09-01',amount=amount,account_id=account,name=ident,personal_finance_category={'primary':cat,'detailed':sub}),{'a':'Checking','b':'Credit'})
  reimbursements.view(self.c)
 def tearDown(self):self.c.close()
 def test_income_spending_and_net_reconcile(self):
  for metric,expected in [('income',1000),('spend',150),('net',850),('guide',150)]:
   result=explanation(self.c,metric,'2026-09')
   self.assertEqual(result['total'],expected)
   self.assertAlmostEqual(sum(r['value'] for r in result['rows']),expected)
  self.assertEqual(explanation(self.c,'spend','2026-09',account='b')['total'],50)
 def test_target_rows_sum_to_total(self):
  for metric in ('budget','pace'):
   result=explanation(self.c,metric,'2026-09')
   self.assertAlmostEqual(sum(r['value'] for r in result['rows']),result['total'])
 def test_invalid_metric(self):
  with self.assertRaises(ValueError):explanation(self.c,'anything','2026-09')
 def test_empty_portfolio_and_cash(self):
  for metric in ('portfolio','cash'):
   result=explanation(self.c,metric,'2026-09');self.assertEqual(result['total'],0);self.assertEqual(result['rows'],[])

class AssetTests(unittest.TestCase):
 def test_fingerprint_changes_only_with_content(self):
  with tempfile.TemporaryDirectory() as folder:
   p=Path(folder)/'app.js';p.write_text('first');assets=Assets(folder);first=assets.url('app.js')
   self.assertEqual(assets.url('app.js'),first)
   p.write_text('second');self.assertNotEqual(assets.url('app.js'),first)
 def test_revision_tracks_database_and_wal(self):
  with tempfile.TemporaryDirectory() as folder:
   db=Path(folder)/'db';db.write_bytes(b'one');old=revision(db)
   Path(str(db)+'-wal').write_bytes(b'write');self.assertNotEqual(revision(db),old)
