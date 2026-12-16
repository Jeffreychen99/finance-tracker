"""Free, dated State Street allocation tables; no inferred fund weights."""
import json
from html.parser import HTMLParser
from collections import defaultdict
from datetime import datetime
import requests
URLS={
 'SPY':'https://www.ssga.com/us/en/individual/etfs/state-street-spdr-sp-500-etf-trust-spy',
 'XLE':'https://www.ssga.com/us/en/institutional/etfs/state-street-energy-select-sector-spdr-etf-xle',
 'BIL':'https://www.ssga.com/us/en/intermediary/etfs/state-street-spdr-bloomberg-1-3-month-t-bill-etf-bil',
}
MAPPING={'Information Technology':'Broad technology','Health Care':'Healthcare','Financials':'Financial services','Consumer Discretionary':'Consumer goods & services','Consumer Staples':'Consumer goods & services','Industrials':'Industrials & transport','Energy':'Energy','Materials':'Materials','Utilities':'Utilities','Real Estate':'Real estate','Communication Services':'Communications','Treasury':'Government bonds','Treasuries':'Government bonds','Cash':'Cash','Oil, Gas & Consumable Fuels':'Energy','Energy Equipment & Services':'Energy'}
class Tables(HTMLParser):
 def __init__(self):super().__init__();self.tables={}
 def handle_starttag(self,tag,attrs):
  a=dict(attrs)
  if tag=='input' and a.get('id') in ('fund-sector-breakdown','fund-industry-allocation'):
   self.tables[a['id']]=json.loads(a.get('value','{}'))
def parse(raw,ticker,url):
 parser=Tables();parser.feed(raw)
 table=parser.tables.get('fund-sector-breakdown') or parser.tables.get('fund-industry-allocation')
 if not table:raise ValueError('Issuer allocation table not found')
 values=defaultdict(float)
 for row in table['attrArray']:
  label=row['name']['value'];category=MAPPING.get(label)
  if category:values[category]+=float(row['weight']['value'].rstrip('%'))
 return {'ticker':ticker,'as_of':datetime.strptime(table['asOfDateSimple'],'%b %d %Y').date().isoformat(),'url':url,'weights':[{'category':k,'percent':str(v)} for k,v in values.items()]}
def fetch(ticker):
 url=URLS[ticker];response=requests.get(url,timeout=(5,20));response.raise_for_status()
 return parse(response.text,ticker,url)
