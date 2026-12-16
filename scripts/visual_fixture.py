"""Local visual-test server with synthetic data and no external calls."""
import json,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import test_tracker,investment_data,historical_prices,dashboard
from contextlib import contextmanager
@contextmanager
def demo():
 fixture=test_tracker.TrackerTests();fixture.setUp()
 try:
     investment_data.init(fixture.c);historical_prices.init(fixture.c)
     accounts=[{'account_id':'demo'+str(i),'name':name,'type':'investment','subtype':'brokerage','balances':{'current':10000,'iso_currency_code':'USD'}} for i,name in enumerate(['Individual brokerage','Joint brokerage','Long editable account name'])]
     securities=[{'security_id':'s'+str(i),'ticker_symbol':ticker,'name':name,'type':'equity','sector':'Technology','industry':'Software'} for i,(ticker,name) in enumerate([('AAA','Example Semiconductor Company'),('BBB','Example Long Technology Holdings'),('CCC','Example Infrastructure Corporation')])]+[{'security_id':'cash','name':'Cash','type':'cash'}]
     holdings=[]
     for i,a in enumerate(accounts):
         holdings.extend([{'account_id':a['account_id'],'security_id':'s'+str(i),'quantity':100,'institution_value':9000,'iso_currency_code':'USD'},{'account_id':a['account_id'],'security_id':'cash','quantity':1000,'institution_value':1000,'iso_currency_code':'USD'}])
     from datetime import date,timedelta,datetime,timezone
     for ticker in ('AAA','BBB','CCC'):
         prices={(date.today()-timedelta(days=i)).isoformat():90-i for i in range(8)}
         fixture.c.execute('INSERT INTO historical_quotes VALUES(?,?,?,?)',(ticker,datetime.now(timezone.utc).isoformat(),json.dumps({'currency':'USD','prices':prices}),''))
     fixture.c.execute('INSERT INTO investment_snapshots VALUES(?,?,?,?,?)',('demo','Schwab',json.dumps({'accounts':accounts,'securities':securities,'holdings':holdings}),'2026-09-18',''));fixture.c.commit()
     import ai_review,llm_client
     ai_review.init(fixture.c);llm_client.init(fixture.c)
     review={'summary':'Spending commentary must not appear in investments','spending':[],'accounts':[],'investments':[{'title':'Reduce one concentrated position','assessment':'Example position is 30% of the portfolio.','action':'Reduce AAA to an illustrative 20% weight.','steps':['Check the tax lots before selling.'],'confidence':'Synthetic test','evidence_ids':['portfolio']}],'strengths':[],'unknowns':[]}
     fixture.c.execute('INSERT OR REPLACE INTO ai_reviews VALUES(?,?,?,?,?,?)',(date.today().strftime('%Y-%m'),json.dumps(review),'fixture','2026-09-18','fixture',''))
     asset={'name':'AAA','ticker':'AAA','full_name':'Example Semiconductor','asset_type':'Stock','impact':'Weak buy','action':'No trade suggested; wait for confirmation.','trade_percent':'','street':'Example sourced view','rating_url':''}
     news={'data':{'stories':[{'title':'Example market event','url':'https://example.com','event':'A synthetic market update.','relevance':'Relevant to AAA','assets':[asset]}]},'created':'2026-09-18'}
     fixture.c.execute('INSERT OR REPLACE INTO llm_cache VALUES(?,?,?,?)',('news_enriched_latest','portfolio_web_news',json.dumps(news),'2026-09-18'));fixture.c.commit()
     import sync_local
     for tid,amount,category,sub in [('rent',3440,'RENT_AND_UTILITIES','RENT_AND_UTILITIES_RENT'),('dinner',1128,'FOOD_AND_DRINK','FOOD_AND_DRINK_RESTAURANT'),('coffee',35,'FOOD_AND_DRINK','FOOD_AND_DRINK_COFFEE'),('personal',1985,'GENERAL_MERCHANDISE','GENERAL_MERCHANDISE_OTHER'),('grocery',236,'FOOD_AND_DRINK','FOOD_AND_DRINK_GROCERIES'),('utility',168,'RENT_AND_UTILITIES','RENT_AND_UTILITIES_ELECTRICITY'),('health',18,'MEDICAL','MEDICAL_PRIMARY_CARE'),('bus',65,'TRANSPORTATION','TRANSPORTATION_PUBLIC_TRANSIT')]:
         sync_local.upsert(fixture.c,{'transaction_id':tid,'date':date.today().isoformat(),'amount':amount,'merchant_name':tid,'personal_finance_category':{'primary':category,'detailed':sub}},{})
     fixture.c.commit()
     yield fixture
 finally:fixture.tearDown()

if __name__=='__main__':
 with demo():dashboard.app.run(host='127.0.0.1',port=8882,debug=False)
