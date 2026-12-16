import unittest
import test_tracker,budget,sync_local,dashboard,reimbursements

class RetiredTripTests(unittest.TestCase):
    setUp=test_tracker.TrackerTests.setUp
    tearDown=test_tracker.TrackerTests.tearDown
    def test_migration_preserves_totals_and_later_edits(self):
        budget.init(self.c)
        sync_local.upsert(self.c,{'transaction_id':'expense','date':'2026-08-28','amount':100,'personal_finance_category':{'primary':'FOOD_AND_DRINK','detailed':'FOOD_AND_DRINK_RESTAURANT'}},{})
        self.c.execute("INSERT INTO transaction_events VALUES('expense','Wedding')")
        self.c.execute("DELETE FROM app_migrations WHERE name='retire_trips'")
        budget.init(self.c)
        result=budget.report(self.c,'2026-08')
        self.assertEqual(result['total'],100)
        self.assertEqual(next(r for r in result['rows'] if r['name']=='Personal / other')['actual'],100)
        self.c.execute("UPDATE category_labels SET category='FOOD_AND_DRINK',subcategory='FOOD_AND_DRINK_RESTAURANT'")
        budget.init(self.c)
        self.assertEqual(next(r for r in budget.report(self.c,'2026-08')['rows'] if r['name']=='Dining / drinks')['actual'],100)
    def test_no_trip_ui_or_routes(self):
        client=dashboard.app.test_client();page=client.get('/').get_data(as_text=True)
        for phrase in ['Trip / event','Trips and one-off','Assign event','One-off','event-names']:self.assertNotIn(phrase,page)
        self.assertEqual(client.post('/trips').status_code,404)
        self.assertEqual(client.post('/trip-suggestion').status_code,404)
        self.assertEqual(page.count('<details'),page.count('</details>'))
        self.assertEqual(page.count('<div'),page.count('</div>'))
        self.assertEqual(page.count('<form'),page.count('</form>'))
