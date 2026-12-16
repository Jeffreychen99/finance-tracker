"""Daily cached public macro headlines. No portfolio data leaves the laptop."""
import json,sqlite3,requests
from datetime import datetime,timezone
from email.utils import parsedate_to_datetime
from xml.etree import ElementTree
from urllib.parse import urlparse

FEEDS=[('BBC Business','https://feeds.bbci.co.uk/news/business/rss.xml','Business and trade developments may affect earnings, currencies and global equity markets.'),('Federal Reserve','https://www.federalreserve.gov/feeds/press_monetary.xml','Rates, liquidity and banking policy can affect equity valuations and bonds.'),('BLS inflation','https://www.bls.gov/feed/cpi.rss','Inflation releases can change rate expectations, bond yields and equity valuations.'),('BLS employment','https://www.bls.gov/feed/empsit.rss','Employment releases can change rate expectations and consumer demand.')]

def read(c,force=False):
    c.execute('CREATE TABLE IF NOT EXISTS investment_news(source TEXT PRIMARY KEY,checked TEXT,data TEXT,error TEXT)')
    today=datetime.now(timezone.utc).date().isoformat()
    for source,url,reason in FEEDS:
        old=c.execute('SELECT checked FROM investment_news WHERE source=?',(source,)).fetchone()
        if old and old[0][:10]==today and not force:continue
        checked=datetime.now(timezone.utc).isoformat()
        try:
            response=requests.get(url,timeout=12,headers={'User-Agent':'PersonalFinanceTracker/1.0'});response.raise_for_status()
            entries=[]
            for node in ElementTree.fromstring(response.content).findall('.//item'):
                link=node.findtext('link') or '';title=node.findtext('title') or '';published=node.findtext('pubDate') or ''
                if urlparse(link).scheme!='https':continue
                try:stamp=parsedate_to_datetime(published).timestamp()
                except (ValueError,TypeError):stamp=0
                relevance=reason
                if any(word in title.lower() for word in ('china','chinese','tariff','trade war')): relevance='China and trade: may affect Chinese equities, exporters and supply chains; check your country and industry exposure.'
                elif any(word in title.lower() for word in ('chip','semiconductor','artificial intelligence')): relevance='Technology: may affect chip makers and technology-heavy equity funds.'
                entries.append({'title':title,'url':link,'published':published,'stamp':stamp,'reason':relevance,'source':source})
            c.execute('INSERT INTO investment_news VALUES(?,?,?,?) ON CONFLICT(source) DO UPDATE SET checked=excluded.checked,data=excluded.data,error=excluded.error',(source,checked,json.dumps(entries[:15]),''))
        except (requests.RequestException,ElementTree.ParseError,ValueError):
            c.execute("INSERT INTO investment_news VALUES(?,?,'[]',?) ON CONFLICT(source) DO UPDATE SET checked=excluded.checked,error=excluded.error",(source,checked,'Feed unavailable; showing any cached headlines.'))
    rows=[row for row in c.execute('SELECT source,checked,data,error FROM investment_news').fetchall() if row[0] in {feed[0] for feed in FEEDS}]
    headlines=sorted([x for _,_,data,_ in rows for x in json.loads(data)],key=lambda x:-x['stamp'])[:20]
    return headlines,rows
