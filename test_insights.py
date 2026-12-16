import json,sqlite3,unittest
from datetime import date,datetime,timezone,timedelta
import action_preferences,portfolio_insights,earnings_calendar,data_freshness

class InsightsTests(unittest.TestCase):
    def test_preferences_restore_and_expiry(self):
        c=sqlite3.connect(':memory:');item={'key':'budget','title':'Review budget'}
        visible,_=action_preferences.apply(c,[item],'spending');key=visible[0]['key']
        c.execute('INSERT INTO action_preferences VALUES(?,?,?,?)',(key,item['title'],'spending','dismissed'))
        self.assertEqual(action_preferences.apply(c,[item],'spending')[0],[])
        self.assertEqual(len(action_preferences.apply(c,[item],'investments')[0]),1)
        c.execute('UPDATE action_preferences SET until_date=?',((date.today()-timedelta(days=1)).isoformat(),))
        self.assertEqual(len(action_preferences.apply(c,[item],'spending')[0]),1)
        c.execute('DELETE FROM action_preferences');self.assertEqual(len(action_preferences.apply(c,[item],'spending')[0]),1)

    def test_partial_lookthrough_does_not_double_count_funds(self):
        c=sqlite3.connect(':memory:');portfolio_insights.init(c)
        c.execute('INSERT INTO fund_components VALUES(?,?,?,?,?,?)',('FUND',json.dumps([{'ticker':'ABC','name':'Company','weight':.25}]),'https://example.com','2026-09-15','2026-09-14',''))
        p={'holdings':[{'ticker':'ABC','name':'Company','type':'equity','value':100},{'ticker':'FUND','name':'Fund','type':'etf','value':400}]}
        result=portfolio_insights.report(c,p)
        self.assertEqual(result['stocks'][0]['total'],200)
        self.assertEqual(result['covered'],100);self.assertEqual(result['unknown'],300)
        self.assertEqual(result['coverage'],25)

    def test_bad_fund_weights_rejected(self):
        row='<tr><td>1</td><td>ABC</td><td>Company</td><td>125%</td></tr>'
        with self.assertRaises(ValueError):portfolio_insights.parse(row)

    def test_confirmed_calendar_ignores_publication_dates_and_past_events(self):
        future=(date.today()+timedelta(days=7)).isoformat()
        raw='<script type="application/ld+json">'+json.dumps([{'@type':'NewsArticle','name':'Earnings announced','datePublished':future},{'@type':'Event','name':'Quarterly Earnings Call','startDate':future}])+'</script>'
        events=earnings_calendar.parse(raw,'https://issuer.example/calendar')
        self.assertEqual(len(events),1);self.assertEqual(events[0]['date'],future)
        self.assertEqual(earnings_calendar.parse(raw.replace(future,'2020-01-01'),'https://issuer.example'),[])

    def test_freshness_failed_fetch_is_not_recent(self):
        now=datetime.now(timezone.utc)
        self.assertEqual(data_freshness.status(now.isoformat(),'ERROR'),'Update failed — saved data')
        self.assertEqual(data_freshness.status((now-timedelta(days=3)).isoformat()),'Stale · over 48 hours')
        self.assertEqual(data_freshness.status(None),'Not fetched')

class ActionRouteTests(unittest.TestCase):
    from test_tracker import TrackerTests
    setUp=TrackerTests.setUp
    tearDown=TrackerTests.tearDown

    def test_dismiss_restore_and_csrf(self):
        from unittest.mock import patch
        import dashboard,action_items
        item={'key':'sample','title':'Sample recommendation','evidence':'Test','next':'Review','link':'/'}
        client=dashboard.app.test_client();client.get('/')
        with client.session_transaction() as session:csrf=session['csrf']
        key=action_preferences.identify(item,'spending')
        form={'key':key,'tab':'spending','operation':'dismiss','csrf':csrf}
        self.assertEqual(client.post('/actions/preference',data={**form,'csrf':''}).status_code,403)
        with patch.object(action_items,'in_tab',return_value=[item]):
            self.assertEqual(client.post('/actions/preference',data=form).status_code,302)
        self.assertEqual(action_preferences.apply(self.c,[item],'spending')[0],[])
        self.c.commit()
        self.assertEqual(client.post('/actions/preference',data={**form,'operation':'restore'}).status_code,302)
        self.assertEqual(len(action_preferences.apply(self.c,[item],'spending')[0]),1)
