from mover_rankings import rankings
"""Public daily closes cached locally; reconstruction never changes account snapshots."""
import json,math,re,sqlite3,threading,os
from datetime import date,datetime,timezone,timedelta
from concurrent.futures import ThreadPoolExecutor
from bisect import bisect_right
from urllib.parse import quote
import requests
_lock=threading.Lock()
_fetch_lock=threading.Lock()
_job_error=''
def init(c):
    c.execute('CREATE TABLE IF NOT EXISTS historical_quotes(ticker TEXT PRIMARY KEY,checked TEXT,data TEXT,error TEXT)')
def fetch(ticker,period="3mo",interval="1d"):
    if (period,interval) not in {('1d','5m'),('5d','1d'),('1mo','1d'),('3mo','1d'),('6mo','1d'),('1y','1d'),('2y','1d')}:raise ValueError('Unsupported history range')
    try:
        r=requests.get('https://query1.finance.yahoo.com/v8/finance/chart/'+quote(ticker,safe='')+'?range='+period+'&interval='+interval+'&includePrePost=false',headers={'User-Agent':'Mozilla/5.0'},timeout=15);r.raise_for_status()
        result=r.json()['chart']['result'][0];closes=result['indicators']['quote'][0]['close']
        values={datetime.fromtimestamp(t,timezone.utc).date().isoformat():v for t,v in zip(result['timestamp'],closes) if isinstance(v,(int,float)) and math.isfinite(v) and v>0}
        meta=result['meta'];price=meta.get('regularMarketPrice');quote_time=meta.get('regularMarketTime')
        if isinstance(price,(int,float)) and math.isfinite(price) and price>0 and isinstance(quote_time,(int,float)):
            quote_day=datetime.fromtimestamp(quote_time,timezone.utc).date().isoformat()
            values[quote_day]=price
        return ticker,{'currency':meta['currency'],'prices':values,'quote_time':quote_time,'series':[{'day':datetime.fromtimestamp(t,timezone.utc).isoformat(),'price':v} for t,v in zip(result['timestamp'],closes) if isinstance(v,(int,float)) and math.isfinite(v) and v>0][-600:] if interval!='1d' else [],'meta':{key:meta[key] for key in ('symbol','longName','shortName','fullExchangeName','exchangeName','regularMarketVolume','regularMarketDayLow','regularMarketDayHigh','fiftyTwoWeekLow','fiftyTwoWeekHigh') if key in meta}},''
    except (requests.RequestException,KeyError,TypeError,ValueError,IndexError):return ticker,{},'Historical prices unavailable'
from performance_metrics import timed
@timed('quotes.refresh')
def refresh(db,force=False):
    import investment_data
    if os.getenv("ENABLE_HISTORICAL_PRICE_LOOKUPS","1")!="1":return
    # Serialize refreshes, but never hold a database transaction during network I/O.
    with _fetch_lock:
        with sqlite3.connect(db,timeout=15) as c:
            init(c);p=investment_data.report(c)
            tickers=sorted({h['ticker'] for h in p['holdings'] if re.fullmatch(r'[A-Za-z0-9.^=-]{1,20}',h['ticker']) and h['type']!='cash'})
            now=datetime.now(timezone.utc);done=set()
            if not force:
                for ticker,checked in c.execute('SELECT ticker,checked FROM historical_quotes'):
                    try:
                        checked_at=datetime.fromisoformat(checked)
                        if checked_at.tzinfo and 0<=(now-checked_at).total_seconds()<300:done.add(ticker)
                    except ValueError:pass
        pending=[t for t in tickers if t not in done]
        if not pending:return
        with ThreadPoolExecutor(max_workers=min(8,len(pending))) as pool:results=list(pool.map(fetch,pending))
        stamp=datetime.now(timezone.utc).isoformat()
        with sqlite3.connect(db,timeout=15) as c:
            for ticker,data,error in results:
                if error:
                    # Retain the previous snapshot for history, exclude it from daily movement.
                    c.execute("INSERT INTO historical_quotes VALUES(?,?,'{}',?) ON CONFLICT(ticker) DO UPDATE SET checked=excluded.checked,error=excluded.error",(ticker,stamp,error))
                else:c.execute('INSERT OR REPLACE INTO historical_quotes VALUES(?,?,?,?)',(ticker,stamp,json.dumps(data),''))
def start(db,force=False):
    if os.getenv("ENABLE_HISTORICAL_PRICE_LOOKUPS","1")!="1":return False
    if not _lock.acquire(False):return False
    def run():
        global _job_error
        try:
            _job_error='';refresh(db,force=force)
        except Exception:_job_error='Price refresh could not finish. Saved values are preserved.'
        finally:_lock.release()
    threading.Thread(target=run,daemon=True).start()
    return True

def status(db):
    with sqlite3.connect(db,timeout=15) as c:
        init(c);revision=c.execute('SELECT max(checked) FROM historical_quotes').fetchone()[0]
        failures=c.execute("SELECT count(*) FROM historical_quotes WHERE error<>''").fetchone()[0]
    return {'running':_lock.locked(),'revision':revision or '', 'error':_job_error,'failures':failures}
def reconstruct(c,p,today=None,days=7):
    init(c);today=today or date.today();start=today-timedelta(days=days-1)
    quotes={t:json.loads(raw) for t,raw,error in c.execute('SELECT ticker,data,error FROM historical_quotes') if not error}
    dates=[start+timedelta(days=i) for i in range(days)]
    rows=[{'day':day.isoformat(),'value':p['net']} for day in dates]
    earliest=[(day-timedelta(days=4)).isoformat() for day in dates]
    covered=0
    for h in p['holdings']:
        data=quotes.get(h['ticker']);qty=h.get('quantity');value=h['value']
        if not data or data.get('currency')!=p['currency'] or not isinstance(qty,(int,float)) or not math.isfinite(qty) or qty<=0:continue
        prices=data['prices'];quote_days=sorted(prices);daily=[]
        for row,cutoff in zip(rows,earliest):
            # ISO dates sort chronologically. Keep the latest close as of this day.
            index=bisect_right(quote_days,row['day'])-1
            if index<0 or quote_days[index]<cutoff:break
            daily.append(prices[quote_days[index]])
        if len(daily)!=days:continue
        # Avoid symbol/exchange mismatches and split/unit errors relative to reported valuation.
        if not value>0 or not .7<=daily[-1]*qty/value<=1.3:continue
        covered+=abs(value)
        for row,price in zip(rows,daily):row['value']+=qty*(price-daily[-1])
    return {'rows':rows,'currency':p['currency'],'coverage':100*covered/p['gross'] if p['gross'] else 0} if covered else None


def daily_movement(c,p,today=None):
    """Latest common market session, using current quantities and public daily quotes."""
    import investment_data
    init(c);today=today or date.today();candidates=[];checked_times=[]
    quotes={}
    for t,checked,raw,error in c.execute('SELECT ticker,checked,data,error FROM historical_quotes'):
        if not error:
            quotes[t]=json.loads(raw);quotes[t]['checked']=checked
    for h in p['holdings']:
        data=quotes.get(h['ticker']);qty=h.get('quantity')
        if h['type']!='equity' or not data or data.get('currency')!=p['currency'] or not isinstance(qty,(int,float)) or not math.isfinite(qty) or qty<=0:continue
        days=sorted(d for d in data['prices'] if d<=today.isoformat())
        if len(days)<2 or (today-date.fromisoformat(days[-1])).days>4:continue
        start,end=days[-2:];previous,current=data['prices'][start],data['prices'][end]
        if not h['value']>0 or not .7<=current*qty/h['value']<=1.3:continue
        candidates.append((h,qty,start,end,previous,current));checked_times.append(data.get('checked',''))
    if not candidates:return None
    latest=max(x[3] for x in candidates);rows={};accounts={};covered=0;total=0;dates=set()
    for h,qty,start,end,previous,current in candidates:
        if end!=latest:continue
        change=qty*(current-previous);total+=change;covered+=abs(h['value']);dates.add((start,end))
        aid=h.get('account_id')
        if aid:
            account=accounts.setdefault(aid,{'value':0,'covered':0})
            account['value']+=change;account['covered']+=abs(h['value'])
        key=h['ticker']
        if key not in rows:
            rows[key]={'ticker':h['ticker'],'name':re.split(r'\s+-\s+|,|\s+(?:Inc\.?|Corp(?:oration)?\.?|Ltd\.?|plc)\b',h['name'],maxsplit=1,flags=re.I)[0].strip(),'business':investment_data.business_area(h),'value':0,'percent':100*(current/previous-1)}
        rows[key]['value']+=change
    return {'value':total,'covered':covered,'dates':sorted(dates),**rankings(rows.values()),'accounts':accounts,'daily':True,'as_of':latest,'checked':min(checked_times) if checked_times else ''}
