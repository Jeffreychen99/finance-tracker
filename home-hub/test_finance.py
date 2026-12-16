import hashlib, importlib.util, json, os, sqlite3, sys, tempfile, unittest
from pathlib import Path
TRACKER=Path(os.environ.get('FINANCE_PROJECT',str(Path(__file__).resolve().parent.parent)))
sys.path.insert(0,str(TRACKER))
spec=importlib.util.spec_from_file_location('summary',Path(__file__).with_name('finance-summary.py'))
summary=importlib.util.module_from_spec(spec);spec.loader.exec_module(summary)

class SummaryTests(unittest.TestCase):
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name);(self.root/'state').mkdir()
  self.db=self.root/'state/finance.db';self.c=sqlite3.connect(self.db)
  self.c.executescript('''CREATE TABLE transactions(transaction_id TEXT PRIMARY KEY,account_id TEXT,account_name TEXT,date TEXT,merchant TEXT,description TEXT,amount REAL,payment_channel TEXT,category TEXT,subcategory TEXT,pending INTEGER,raw_json TEXT,item_id TEXT,excluded INTEGER,exclude_reason TEXT);CREATE TABLE sync_state(item_id TEXT PRIMARY KEY,cursor TEXT,last_success TEXT,error TEXT);''')
  import reimbursements
  reimbursements.view(self.c)
 def tearDown(self):self.c.close();self.temp.cleanup()
 def add(self,tid,amount,category='FOOD_AND_DRINK',pending=0,excluded=0,currency='USD'):
  self.c.execute('INSERT INTO transactions VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',(tid,'a','Checking','2026-11-01',tid,tid,amount,'',category,'INCOME_SALARY' if category=='INCOME' else '',pending,json.dumps({'iso_currency_code':currency}),'item',excluded,''))
 def test_reimbursements_and_exclusions_reconcile_without_writing(self):
  self.add('salary',-1000,'INCOME');self.add('food',100);self.add('pending',500,pending=1);self.add('transfer',300,excluded=1)
  self.add('repay',-20,excluded=1);self.add('category-credit',-10,excluded=1)
  self.c.execute("INSERT INTO reimbursements VALUES('repay','food')")
  self.c.execute("INSERT INTO category_reimbursements VALUES('category-credit','Food','2026-11')")
  self.c.commit();before=hashlib.sha256(self.db.read_bytes()).digest()
  s=summary.summarize(self.root)
  self.assertEqual(s['income'],1000);self.assertEqual(s['spending'],70);self.assertEqual(s['net'],930)
  self.assertEqual(sum(x['amount'] for x in s['categories']),70)
  self.assertEqual(len(s['recent']),1);self.assertEqual(hashlib.sha256(self.db.read_bytes()).digest(),before)
 def test_empty_month(self):
  self.add('food',100);self.c.commit();s=summary.summarize(self.root,'2025-01');self.assertTrue(s['empty']);self.assertEqual(s['recent'],[])
 def test_mixed_currency_flag(self):
  self.add('usd',100);self.add('eur',100,currency='EUR');self.c.commit();self.assertTrue(summary.summarize(self.root)['mixedCurrencies'])
 def test_missing_database_not_created(self):
  with tempfile.TemporaryDirectory() as missing:
   with self.assertRaises(sqlite3.OperationalError):summary.summarize(missing)
   self.assertFalse((Path(missing)/'state/finance.db').exists())
if __name__=='__main__':unittest.main()
