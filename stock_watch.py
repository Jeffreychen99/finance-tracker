"""Dated company headlines for the largest reported stock positions."""
import json,re
from collections import defaultdict
from datetime import datetime,timezone
from urllib.parse import urlencode,urlparse
from email.utils import parsedate_to_datetime
from xml.etree import ElementTree
import requests
import investment_data

def targets(c):
    totals=defaultdict(float);names={}
    for h in investment_data.report(c)['holdings']:
        if h['type']=='equity' and re.fullmatch(r'[A-Z0-9.\-]{1,12}',h['ticker']):
            totals[h['ticker']]+=abs(h['value']);names[h['ticker']]=h['name']
    return [(ticker,names[ticker]) for ticker in sorted(totals,key=totals.get,reverse=True)[:5]]

def init(c):
    c.execute('CREATE TABLE IF NOT EXISTS stock_watch(ticker TEXT PRIMARY KEY,checked TEXT,data TEXT,error TEXT)')

def refresh(c,force=False):
    init(c);today=datetime.now(timezone.utc).date().isoformat()
    for ticker,name in targets(c):
        old=c.execute('SELECT checked FROM stock_watch WHERE ticker=?',(ticker,)).fetchone()
        if old and old[0][:10]==today and not force:continue
        checked=datetime.now(timezone.utc).isoformat()
        url='https://news.google.com/rss/search?'+urlencode({'q':f'"{name.split(" - ")[0]}" stock earnings when:7d','hl':'en-US','gl':'US','ceid':'US:en'})
        try:
            r=requests.get(url,timeout=10);r.raise_for_status();entries=[]
            for node in ElementTree.fromstring(r.content).findall('.//item')[:5]:
                link=node.findtext('link') or '';title=node.findtext('title') or '';published=node.findtext('pubDate') or ''
                if urlparse(link).scheme!='https':continue
                try:stamp=parsedate_to_datetime(published).timestamp()
                except (ValueError,TypeError):continue
                entries.append({'title':title,'url':link,'published':published,'stamp':stamp})
            c.execute('INSERT OR REPLACE INTO stock_watch VALUES(?,?,?,?)',(ticker,checked,json.dumps(entries),''))
        except (requests.RequestException,ElementTree.ParseError):
            c.execute("INSERT INTO stock_watch VALUES(?,?,'[]',?) ON CONFLICT(ticker) DO UPDATE SET checked=excluded.checked,error=excluded.error",(ticker,checked,'News unavailable'))

def recommendation(c):
    init(c);now=datetime.now(timezone.utc).timestamp();candidates=[]
    for ticker,name in targets(c):
        row=c.execute('SELECT data FROM stock_watch WHERE ticker=?',(ticker,)).fetchone()
        for entry in json.loads(row[0]) if row else []:
            if 0<=now-entry['stamp']<=7*86400:candidates.append((entry['stamp'],ticker,entry))
    if not candidates:return None
    _,ticker,entry=max(candidates,key=lambda x:x[0])
    return {'title':f'Review {ticker} company news','evidence':entry['title']+' · '+entry['published'],'next':'This is one of your five largest stock positions. Check the company investor-relations announcement for earnings dates and guidance; a headline is not a confirmed event calendar or a trade signal.','link':entry['url']}
