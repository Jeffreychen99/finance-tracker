"""Partial fund look-through, with explicit coverage and source dates."""
import re,json,html,math
from datetime import datetime,timezone
from collections import defaultdict
import requests

def text(raw):return html.unescape(re.sub('<[^>]+>',' ',raw)).strip()
def init(c):c.execute('CREATE TABLE IF NOT EXISTS fund_components(ticker TEXT PRIMARY KEY,data TEXT,source TEXT,checked TEXT,as_of TEXT,error TEXT)')
def parse(raw):
    entries=[];seen=set()
    for row in re.findall(r'<tr\b[^>]*>(.*?)</tr>',raw,re.S):
        cells=re.findall(r'<td\b[^>]*>(.*?)</td>',row,re.S)
        if len(cells)<4:continue
        symbol=text(cells[1]);weight=text(cells[3])
        if not re.fullmatch(r'[A-Z0-9.\-]{1,15}',symbol) or not re.fullmatch(r'\d+(?:\.\d+)?%',weight):continue
        value=float(weight[:-1])/100
        if symbol not in seen and 0<value<=1:
            entries.append({'ticker':symbol,'name':text(cells[2]),'weight':value});seen.add(symbol)
    if not entries or sum(x['weight'] for x in entries)>1.02:raise ValueError('Invalid holdings weights')
    # Rounding can slightly exceed 100%; do not silently scale the data.
    if sum(x['weight'] for x in entries)>1:raise ValueError('Weights exceed 100%')
    return entries

def refresh(c,portfolio,force=False):
    init(c);today=datetime.now(timezone.utc).date().isoformat()
    funds={h['ticker']:h['type'] for h in portfolio['holdings'] if h['type'] in ('etf','mutual fund') and re.fullmatch(r'[A-Z0-9.\-]{1,15}',h['ticker'])}
    from concurrent.futures import ThreadPoolExecutor
    pending=[]
    for ticker,kind in funds.items():
        old=c.execute('SELECT checked FROM fund_components WHERE ticker=?',(ticker,)).fetchone()
        if old and old[0][:10]==today and not force:continue
        pending.append((ticker,kind))
    c.commit()
    def fetch_fund(pair):
        ticker,kind=pair
        url=f'https://stockanalysis.com/etf/{ticker.lower()}/holdings/' if kind=='etf' else f'https://stockanalysis.com/quote/mutf/{ticker}/holdings/'
        now=datetime.now(timezone.utc).isoformat()
        try:
            r=requests.get(url,timeout=12);r.raise_for_status();entries=parse(r.text)
            dates=re.findall(r'(?:as of|updated on|Holdings updated on)\s+([A-Z][a-z]+ \d{1,2}, \d{4})',text(r.text),re.I)
            return ticker,json.dumps(entries),url,now,dates[0] if dates else 'Source does not specify date',''
        except (requests.RequestException,ValueError):return ticker,'[]',url,now,'Unknown','Could not retrieve current holdings; any prior data is retained'
    if not pending:return
    with ThreadPoolExecutor(max_workers=min(4,len(pending))) as pool:results=list(pool.map(fetch_fund,pending))
    for row in results:
        if row[-1]:c.execute("INSERT INTO fund_components VALUES(?,?,?,?,?,?) ON CONFLICT(ticker) DO UPDATE SET checked=excluded.checked,error=excluded.error",row)
        else:c.execute('INSERT OR REPLACE INTO fund_components VALUES(?,?,?,?,?,?)',row)

def report(c,portfolio):
    init(c);cache={t:(json.loads(raw),url,checked,asof,error) for t,raw,url,checked,asof,error in c.execute('SELECT * FROM fund_components')}
    combined=defaultdict(lambda:{'direct':0,'indirect':0,'funds':set(),'name':''});funds={};total=0;covered=0
    for h in portfolio['holdings']:
        if h['value']<0:continue # Long-only breakdown; no misleading netting of shorts.
        if h['type']=='equity' and h['ticker']!='—':
            combined[h['ticker']]['direct']+=h['value'];combined[h['ticker']]['name']=h['name']
        if h['type'] not in ('etf','mutual fund'):continue
        total+=h['value'];rows,url,checked,asof,error=cache.get(h['ticker'],([],None,None,None,'Not fetched'))
        weight=sum(r['weight'] for r in rows);covered+=h['value']*weight
        funds[h['ticker']]={'ticker':h['ticker'],'coverage':weight*100,'source':url,'checked':checked,'as_of':asof,'error':error}
        for r in rows:
            entry=combined[r['ticker']];entry['indirect']+=h['value']*r['weight'];entry['funds'].add(h['ticker']);entry['name']=entry['name'] or r['name']
    stocks=[{'ticker':ticker,**row,'funds':sorted(row['funds']),'total':row['direct']+row['indirect']} for ticker,row in combined.items()]
    stocks.sort(key=lambda row:-row['total'])
    return {'stocks':stocks[:20],'funds':list(funds.values()),'total':total,'covered':covered,'unknown':total-covered,'coverage':100*covered/total if total else 0}
