"""Company-confirmed events only; do not convert predicted dates to confirmations."""
import json,re
from datetime import date,datetime,timezone
from urllib.parse import urljoin
from html.parser import HTMLParser
import requests
import stock_watch

SOURCES={
 'NVDA':'https://investor.nvidia.com/events-and-presentations/events-and-presentations/default.aspx',
 'AAPL':'https://investor.apple.com/investor-relations/default.aspx',
 'VRT':'https://investors.vertiv.com/events-presentations/events-presentations/default.aspx',
 'PANW':'https://investors.paloaltonetworks.com/news-and-events/events-presentations',
 'AMD':'https://ir.amd.com/news-events/ir-calendar'}

def init(c):c.execute('CREATE TABLE IF NOT EXISTS earnings_calendar(ticker TEXT PRIMARY KEY,data TEXT,source TEXT,checked TEXT,error TEXT)')

def parse(raw,url):
    events=[]
    # Structured Event dates refer to the event itself, unlike press-release publication dates.
    def walk(value):
        if isinstance(value,list):
            for child in value:walk(child)
        if not isinstance(value,dict):return
        kind=value.get('@type',[]);kind=[kind] if isinstance(kind,str) else kind
        title=value.get('name','');day=str(value.get('startDate',''))[:10]
        if any(k in ('Event','BusinessEvent') for k in kind) and re.search(r'earnings|financial results',title,re.I):
            try:date.fromisoformat(day)
            except ValueError:return
            if day>=date.today().isoformat():events.append({'date':day,'title':title,'source':url,'time':str(value.get('startDate',''))})
        for child in value.values():
            if isinstance(child,(list,dict)):walk(child)
    for script in re.findall(r'<script[^>]+type=[\"\']application/ld\+json[\"\'][^>]*>(.*?)</script>',raw,re.S|re.I):
        try:walk(json.loads(script))
        except (ValueError,TypeError):continue
    # Equity-story event entries use a machine-readable <time datetime> inside an event block.
    for block in re.findall(r'<(?:article|div)[^>]*class=[\"\'][^\"\']*(?:event-item|event_item)[^\"\']*[\"\'][^>]*>(.*?)</(?:article|div)>',raw,re.S|re.I):
        stamp=re.search(r'<time[^>]+datetime=[\"\']([^\"\']+)',block,re.I)
        title=re.sub('<[^>]+>',' ',block).strip()
        if stamp and re.search(r'earnings|financial results',title,re.I):
            day=stamp[1][:10]
            try:date.fromisoformat(day)
            except ValueError:continue
            if day>=date.today().isoformat():events.append({'date':day,'title':' '.join(title.split())[:180],'source':url,'time':stamp[1]})
    # Explicit event containers used by company IR sites (not news publication blocks).
    for block in re.findall(r'<article\b[^>]*>(.*?)</article>',raw,re.S|re.I):
        machine=re.search(r'<time[^>]+datetime=["\']([^"\']+)',block,re.I)
        display=re.search(r'class=["\'][^"\']*nir-widget--event--date[^"\']*["\'][^>]*>(.*?)</div>',block,re.S)
        heading=re.search(r'class=["\'][^"\']*(?:media-heading|field-nir-event-title)[^"\']*["\'][^>]*>(.*?)</div>',block,re.S)
        if not heading:continue
        title=' '.join(re.sub('<[^>]+>',' ',heading[1]).split())
        if not re.search(r'earnings|financial results',title,re.I):continue
        day=None;time=''
        if machine:day=machine[1][:10];time=machine[1]
        elif display:
            time=' '.join(re.sub('<[^>]+>',' ',display[1]).split())
            match=re.search(r'([A-Z][a-z]{2} \d{1,2}, \d{4})',time)
            if match:day=datetime.strptime(match[1],'%b %d, %Y').date().isoformat()
        if not day:continue
        try:date.fromisoformat(day)
        except ValueError:continue
        link=re.search(r'href=["\']([^"\']+)',heading[1])
        if day>=date.today().isoformat():events.append({'date':day,'title':title,'source':urljoin(url,link[1]) if link else url,'time':time})
    return sorted({(e['date'],e['title']):e for e in events}.values(),key=lambda e:e['date'])

def refresh(c,force=False):
    init(c);today=date.today().isoformat()
    for ticker,_ in stock_watch.targets(c):
        url=SOURCES.get(ticker)
        if not url:continue
        old=c.execute('SELECT checked FROM earnings_calendar WHERE ticker=?',(ticker,)).fetchone()
        if old and old[0][:10]==today and not force:continue
        checked=datetime.now(timezone.utc).isoformat()
        try:
            r=requests.get(url,timeout=12);r.raise_for_status();events=parse(r.text,url)
            c.execute('INSERT OR REPLACE INTO earnings_calendar VALUES(?,?,?,?,?)',(ticker,json.dumps(events),url,checked,''))
        except requests.RequestException:
            c.execute("INSERT INTO earnings_calendar VALUES(?,'[]',?,?,?) ON CONFLICT(ticker) DO UPDATE SET checked=excluded.checked,error=excluded.error",(ticker,url,checked,'Company calendar unavailable'))

def report(c):
    init(c);rows=[]
    for ticker,name in stock_watch.targets(c):
        cached=c.execute('SELECT data,source,checked,error FROM earnings_calendar WHERE ticker=?',(ticker,)).fetchone()
        raw,url,checked,error=cached or ('[]',SOURCES.get(ticker),None,'Not checked')
        rows.append({'ticker':ticker,'name':name,'events':[e for e in json.loads(raw) if e['date']>=date.today().isoformat()],'source':url,'checked':checked,'error':error})
    return rows
