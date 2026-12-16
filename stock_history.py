"""Bounded, on-demand chart history; never fetch on a page-render/read path."""
import json,sqlite3,threading
from datetime import datetime,timezone
import historical_prices

RANGES={'1d':('1d','5m'),'1w':('5d','1d'),'1m':('1mo','1d'),'3m':('3mo','1d'),'6m':('6mo','1d'),'1y':('1y','1d'),'2y':('2y','1d')}
_lock=threading.Lock()
_jobs=set()

def init(c):
    c.execute('CREATE TABLE IF NOT EXISTS stock_chart_history(ticker TEXT,span TEXT,checked TEXT,data TEXT,error TEXT,PRIMARY KEY(ticker,span))')

def read(db,ticker,span):
    with sqlite3.connect(db,timeout=10) as c:
        init(c);row=c.execute('SELECT checked,data,error FROM stock_chart_history WHERE ticker=? AND span=?',(ticker,span)).fetchone()
    with _lock:running=(ticker,span) in _jobs
    data=json.loads(row[1]) if row else {}
    points=data.get('series') or [{'day':day,'price':price} for day,price in sorted(data.get('prices',{}).items())]
    return dict(points=points[-600:] if data.get('currency')=='USD' else [],checked=row[0] if row else '',error=row[2] if row else '',running=running)

def start(db,ticker,span,force=False):
    key=(ticker,span)
    with _lock:
        if key in _jobs:return True
        if len(_jobs)>=2:return False
        with sqlite3.connect(db,timeout=10) as c:
            init(c);row=c.execute('SELECT checked FROM stock_chart_history WHERE ticker=? AND span=?',key).fetchone()
        if row and not force:
            try:
                if (datetime.now(timezone.utc)-datetime.fromisoformat(row[0])).total_seconds()<300:return True
            except ValueError:pass
        _jobs.add(key)
    def run():
        try:
            try:
                _,data,error=historical_prices.fetch(ticker,*RANGES[span])
                from stock_lookup import symbol
                if data and symbol((data.get('meta') or {}).get('symbol') or ticker)!=ticker:data={};error='Quote identity could not be verified.'
                if data and data.get('currency')!='USD':data={};error='USD history is unavailable for this listing.'
            except Exception:data={};error='Price history is unavailable. Try again.'
            with sqlite3.connect(db,timeout=10) as c:
                init(c);stamp=datetime.now(timezone.utc).isoformat()
                if error:c.execute("INSERT INTO stock_chart_history VALUES(?,?,?,'{}',?) ON CONFLICT(ticker,span) DO UPDATE SET checked=excluded.checked,error=excluded.error",(*key,stamp,error))
                else:c.execute('INSERT OR REPLACE INTO stock_chart_history VALUES(?,?,?,?,?)',(*key,stamp,json.dumps(data),''))
                c.execute('DELETE FROM stock_chart_history WHERE (ticker,span) IN (SELECT ticker,span FROM stock_chart_history ORDER BY checked DESC LIMIT -1 OFFSET 128)')
        finally:
            with _lock:_jobs.discard(key)
    threading.Thread(target=run,daemon=True).start();return True
