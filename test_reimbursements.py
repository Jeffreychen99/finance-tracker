import unittest
import test_tracker
import sync_local,budget,reimbursements

class ReimbursementTests(unittest.TestCase):
    setUp=test_tracker.TrackerTests.setUp
    tearDown=test_tracker.TrackerTests.tearDown
    def add(self,tid,amount,merchant='',name='',account='card',day='2026-08-04'):
        sync_local.upsert(self.c,{'transaction_id':tid,'account_id':account,'date':day,'amount':amount,'merchant_name':merchant,'name':name,'iso_currency_code':'USD','personal_finance_category':{'primary':'FOOD_AND_DRINK' if amount>0 else 'INCOME','detailed':'FOOD_AND_DRINK_RESTAURANT' if amount>0 else 'INCOME_SALARY'}},{'card':'BAML','venmo':'Venmo - Personal'})
    def test_multiple_repayments_net_to_original_month(self):
        self.add('dinner',497.64,'Mijote')
        for i in range(3):self.add(str(i),-124,name='Friend Mijote',account='venmo',day='2026-08-03')
        sync_local.reclassify_all(self.c);reimbursements.view(self.c)
        self.assertAlmostEqual(self.c.execute("SELECT amount FROM budget_transactions WHERE transaction_id='dinner'").fetchone()[0],125.64)
        self.assertEqual(self.c.execute("SELECT sum(excluded) FROM budget_transactions WHERE amount<0").fetchone()[0],3)
        self.assertEqual(self.c.execute("SELECT amount FROM transactions WHERE transaction_id='dinner'").fetchone()[0],497.64)
        self.assertAlmostEqual(budget.report(self.c,'2026-08')['total'],125.64)
    def test_ambiguous_and_overpayment_not_matched(self):
        self.add('a',100,'Mijote');self.add('b',100,'Mijote')
        self.add('r',-50,name='Mijote',account='venmo')
        reimbursements.auto_match(self.c)
        self.assertEqual(self.c.execute('SELECT count(*) FROM reimbursements').fetchone()[0],0)
        self.add('large',-150,account='venmo');self.assertFalse(reimbursements.valid(self.c,'large','a'))
    def test_generic_notes_review_and_presentation(self):
        import dashboard
        self.add('meal',120,'Cafe')
        self.add('other',150,'Restaurant')
        self.add('receipt',-68,name='Sarah Brunch',account='venmo')
        sync_local.reclassify_all(self.c);reimbursements.view(self.c)
        reviews=reimbursements.review(self.c,'2026-08')
        self.assertEqual(len(reviews),1)
        self.assertEqual({o['id'] for o in reviews[0]['options'] if o['suggested']},{'meal','other'})
        self.assertIsNone(reviews[0]['linked'])
        self.assertEqual(self.c.execute("SELECT exclude_reason FROM budget_transactions WHERE transaction_id='receipt'").fetchone()[0],'Incoming Venmo payment — review purpose')
        self.c.commit()
        client=dashboard.app.test_client();client.get('/?month=2026-08')
        with client.session_transaction() as sess: token=sess['csrf']
        data={'csrf':token,'receipt':'receipt','expense':'meal','month':'2026-08'}
        self.assertEqual(client.post('/reimbursements',data=data).status_code,302)
        reimbursements.view(self.c)
        self.assertEqual(self.c.execute("SELECT amount FROM budget_transactions WHERE transaction_id='meal'").fetchone()[0],52)
        self.assertEqual(self.c.execute("SELECT exclude_reason FROM budget_transactions WHERE transaction_id='receipt'").fetchone()[0],'Reimbursement applied to expense')
        self.c.commit()
        page=client.get('/?month=2026-08').get_data(as_text=True)
        queue=page.split('id="payments-to-resolve"')[1].split('<summary>Resolved payments</summary>')[0]
        self.assertNotIn('Sarah Brunch',queue)
        self.assertIn('Sarah Brunch',page.split('<summary>Resolved payments</summary>')[1])
        self.assertNotIn('Sarah Brunch',page.split('<summary>Excluded this month')[1].split('</details>')[0])
        data['expense']=''
        self.assertEqual(client.post('/reimbursements',data=data).status_code,302)
        reimbursements.auto_match(self.c)
        self.assertEqual(self.c.execute('SELECT count(*) FROM reimbursements').fetchone()[0],0)

    def test_category_credit_replaces_match_and_preserves_income(self):
        import dashboard
        self.add('dinner',120,'Cafe',day='2026-08-30')
        self.add('receipt',-60,name='Colorado',account='venmo',day='2026-09-08')
        sync_local.reclassify_all(self.c);self.c.commit()
        client=dashboard.app.test_client();client.get('/?month=2026-09')
        with client.session_transaction() as sess:csrf=sess['csrf']
        response=client.post('/reimbursements',data={'csrf':csrf,'receipt':'receipt','expense':'category:Dining / drinks','credit_month':'2026-08','month':'2026-09'})
        self.assertEqual(response.status_code,302)
        self.assertEqual(budget.report(self.c,'2026-08')['total'],60)
        self.assertEqual(budget.report(self.c,'2026-09')['total'],0)
        self.assertEqual(self.c.execute("SELECT amount FROM transactions WHERE transaction_id='dinner'").fetchone()[0],120)
        self.assertEqual(self.c.execute("SELECT excluded FROM budget_transactions WHERE transaction_id='receipt'").fetchone()[0],1)
        self.assertTrue(reimbursements.review(self.c,'2026-09')[0]['ignored'])
        self.c.commit()
        response=client.post('/reimbursements',data={'csrf':csrf,'receipt':'receipt','expense':'dinner','month':'2026-09'})
        self.assertEqual(response.status_code,302)
        self.assertEqual(self.c.execute('SELECT count(*) FROM category_reimbursements').fetchone()[0],0)
        self.assertEqual(budget.report(self.c,'2026-08')['total'],60)

    def test_later_month_payment_reduces_original_month(self):
        self.add('a',100,'Restaurant');self.add('r',-40,account='venmo',day='2026-09-02')
        budget.init(self.c);reimbursements.init(self.c)
        self.c.execute("INSERT INTO reimbursements VALUES('r','a')")
        self.assertEqual(budget.report(self.c,'2026-08')['total'],60)
        self.assertEqual(budget.report(self.c,'2026-09')['total'],0)


    def test_review_options_preserve_capacity_and_currency_validation(self):
        import json
        self.add('meal',100,'Cafe')
        self.add('foreign',100,'Cafe abroad')
        raw=json.loads(self.c.execute("SELECT raw_json FROM transactions WHERE transaction_id='foreign'").fetchone()[0]);raw['iso_currency_code']='EUR'
        self.c.execute("UPDATE transactions SET raw_json=? WHERE transaction_id='foreign'",(json.dumps(raw),))
        self.add('first',-70,name='Brunch',account='venmo')
        self.add('second',-40,name='Brunch',account='venmo')
        reimbursements.init(self.c)
        self.c.execute("INSERT INTO reimbursements VALUES('first','meal')")
        for receipt in reimbursements.review(self.c,'2026-08'):
            expected={eid for eid in ['meal','foreign'] if reimbursements.valid(self.c,receipt['id'],eid)}
            self.assertEqual({option['id'] for option in receipt['options']},expected)
        self.assertTrue(all(not r['options'] for r in reimbursements.review(self.c,'2026-08',include_options=False)))
