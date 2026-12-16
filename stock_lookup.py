"""On-demand public quotes with private, local direct-position arithmetic."""
import json,math,re,sqlite3,threading,secrets
from datetime import datetime,timezone
from flask import Blueprint,render_template,request,session,abort,jsonify
import historical_prices
from investment_data import account_display
import account_names

stocks=Blueprint('stocks',__name__)
_lock=threading.Lock()
_jobs=set()
MAX_QUOTES=128

def symbol(value):
    if not isinstance(value,str):raise ValueError('Enter a ticker, such as AAPL or NVDA.')
    value=value.strip().upper()
    if not re.fullmatch(r'[A-Z][A-Z0-9.-]{0,14}',value):raise ValueError('Enter a ticker, such as AAPL or NVDA.')
    # US class-share notation: accept both BRK.B and BRK-B.
    return re.sub(r'\.([A-Z])$',r'-\1',value)

def finite(value):return isinstance(value,(int,float)) and not isinstance(value,bool) and math.isfinite(value)
def database():
    from dashboard import DB
    return DB

def init(c):
    c.execute('CREATE TABLE IF NOT EXISTS stock_lookup_quotes(ticker TEXT PRIMARY KEY,checked TEXT,data TEXT,error TEXT)')

def owned(c,ticker=None):
    names=account_names.mapping(c);groups={};catalog={}
    try:rows=c.execute('SELECT item_id,name,data,updated,error FROM investment_snapshots').fetchall()
    except sqlite3.OperationalError:rows=[]
    for item,institution,raw,updated,error in rows:
        if not raw:continue
        data=json.loads(raw);securities={x['security_id']:x for x in data.get('securities',[])};accounts={x['account_id']:x for x in data.get('accounts',[])}
        for h in data.get('holdings',[]):
            sec=securities.get(h['security_id'],{})
            if sec.get('type') not in ('equity','etf'):continue
            try:key=symbol(sec.get('ticker_symbol'))
            except ValueError:continue
            if h.get('iso_currency_code')!='USD':continue
            qty=h.get('quantity');value=h.get('institution_value');cost=h.get('cost_basis')
            if finite(qty) and qty==0:continue
            entry=catalog.setdefault(key,{'symbol':key,'name':sec.get('name') or key,'reported_value':0.,'shares':0.,'stale':False})
            for field,v in [('reported_value',value),('shares',qty)]:
                entry[field]=entry[field]+v if entry[field] is not None and finite(v) else None
            entry['stale']=entry['stale'] or bool(error)
            if ticker!=key:continue
            account=(item,h['account_id'])
            row=groups.setdefault(account,{'name':names.get(h['account_id']) or account_display(institution,accounts.get(h['account_id'],{})),'shares':0.,'reported_value':0.,'cost_basis':0.,'updated':updated,'stale':bool(error)})
            for field,v in [('shares',qty),('reported_value',value),('cost_basis',cost)]:
                row[field]=row[field]+v if row[field] is not None and finite(v) else None
    return list(groups.values()),sorted(catalog.values(),key=lambda x:(x['reported_value'] is None,-abs(x['reported_value']) if x['reported_value'] is not None else 0,x['symbol']))

def summary(ticker,data,positions,checked='',error='',now=None):
    now=now or datetime.now(timezone.utc)
    meta=data.get('meta') or {};prices={k:v for k,v in data.get('prices',{}).items() if finite(v) and v>0}
    stamp=data.get('quote_time')
    try:as_of=datetime.fromtimestamp(stamp,timezone.utc) if finite(stamp) else None
    except (ValueError,OverflowError,OSError):as_of=None
    days=sorted(d for d in prices if not as_of or d<=as_of.date().isoformat())
    price=prices[days[-1]] if days and data.get('currency')=='USD' else None
    previous=prices[days[-2]] if price is not None and len(days)>1 else None
    change=price-previous if previous is not None else None
    shares=sum(p['shares'] for p in positions) if positions and all(p['shares'] is not None for p in positions) else None
    total_cost=sum(p['cost_basis'] for p in positions) if positions and all(p['cost_basis'] is not None and p['shares'] is not None and p['shares']>=0 for p in positions) else None
    value=price*shares if price is not None and shares is not None else None
    for p in positions:
        p['value']=price*p['shares'] if price is not None and p['shares'] is not None else None
        p['day_gain']=change*p['shares'] if change is not None and p['shares'] is not None else None
    points=[{'day':d,'price':prices[d]} for d in days][-66:] if price is not None else []
    if points:
        low=min(p['price'] for p in points);high=max(p['price'] for p in points);span=high-low or max(high*.01,1)
        for i,p in enumerate(points):p['x']=24+i*552/max(1,len(points)-1);p['y']=180-(p['price']-low)/span*156
        chart_path=' '.join(('M' if i==0 else 'L')+f"{p['x']:.2f},{p['y']:.2f}" for i,p in enumerate(points))
    else:chart_path=''
    return {'symbol':ticker,'name':meta.get('longName') or meta.get('shortName') or ticker,'exchange':meta.get('fullExchangeName') or meta.get('exchangeName') or '',
      'price':price,'previous':previous,'change':change,'percent':100*change/previous if previous else None,
      'shares':shares,'value':value,'day_gain':change*shares if change is not None and shares is not None else None,
      'unrealized':value-total_cost if value is not None and total_cost is not None else None,
      'positions':positions,'points':points,'path':chart_path,'as_of':as_of.isoformat() if as_of else '',
      'session':days[-1] if days else '', 'checked':checked,'error':error,'stale':bool(as_of and (now-as_of).total_seconds()>4*86400),
      'currency_supported':not data or data.get('currency')=='USD','meta':{k:v for k,v in meta.items() if data.get('currency')=='USD' and k in ('regularMarketVolume','regularMarketDayLow','regularMarketDayHigh','fiftyTwoWeekLow','fiftyTwoWeekHigh') and finite(v)}}

def read(ticker):
    with sqlite3.connect(database(),timeout=10) as c:
        init(c);positions,catalog=owned(c,ticker);row=c.execute('SELECT checked,data,error FROM stock_lookup_quotes WHERE ticker=?',(ticker,)).fetchone()
        if not row:
            # Existing portfolio quotes are useful immediately, before on-demand refresh.
            try:row=c.execute('SELECT checked,data,error FROM historical_quotes WHERE ticker=?',(ticker,)).fetchone()
            except sqlite3.OperationalError:pass
    result=summary(ticker,json.loads(row[1]) if row else {},positions,row[0] if row else '',row[2] if row else '')
    if result['name']==ticker:result['name']=next((x['name'] for x in catalog if x['symbol']==ticker),ticker)
    return result

def start(ticker,force=False):
    with _lock:
        if ticker in _jobs:return True
        if len(_jobs)>=2:return False
        with sqlite3.connect(database()) as c:
            init(c);old=c.execute('SELECT checked FROM stock_lookup_quotes WHERE ticker=?',(ticker,)).fetchone()
        if old and not force:
            try:
                if (datetime.now(timezone.utc)-datetime.fromisoformat(old[0])).total_seconds()<60:return True
            except ValueError:pass
        _jobs.add(ticker)
    def run():
        try:
            try:_,data,error=historical_prices.fetch(ticker)
            except Exception:data={};error='Quote lookup is unavailable. Try Refresh again.'
            try:identity=symbol((data.get('meta') or {}).get('symbol') or ticker)
            except ValueError:identity=None
            if data and identity!=ticker:data={};error='Quote identity could not be verified.'
            with sqlite3.connect(database(),timeout=10) as c:
                init(c);stamp=datetime.now(timezone.utc).isoformat()
                if error:c.execute("INSERT INTO stock_lookup_quotes VALUES(?,?,'{}',?) ON CONFLICT(ticker) DO UPDATE SET checked=excluded.checked,error=excluded.error",(ticker,stamp,error))
                else:c.execute('INSERT OR REPLACE INTO stock_lookup_quotes VALUES(?,?,?,?)',(ticker,stamp,json.dumps(data),''))
                c.execute('DELETE FROM stock_lookup_quotes WHERE ticker IN (SELECT ticker FROM stock_lookup_quotes ORDER BY checked DESC LIMIT -1 OFFSET ?)',(MAX_QUOTES,))
        finally:
            with _lock:_jobs.discard(ticker)
    threading.Thread(target=run,daemon=True).start();return True

@stocks.get('/')
def home():
    session.setdefault('csrf',secrets.token_urlsafe(32));query=request.args.get('symbol','');selected=None;error=''
    with sqlite3.connect(database()) as c:_,catalog=owned(c)
    if query:
        match=next((x for x in catalog if x['name'].casefold()==query.strip().casefold()),None)
        try:selected=symbol(match['symbol'] if match else query)
        except ValueError as e:error=str(e)
    result=read(selected) if selected else None
    return render_template('stocks.html',result=result,selected=selected,query=query,catalog=catalog,lookup_error=error,csrf=session['csrf'])

@stocks.get('/result')
def result():
    try:ticker=symbol(request.args.get('symbol'))
    except ValueError as e:return jsonify(error=str(e)),400
    with _lock:running=ticker in _jobs
    return jsonify(html=render_template('stock_result.html',stock=read(ticker)),running=running)

@stocks.post('/refresh')
def refresh():
    if not session.get('csrf') or not secrets.compare_digest(request.form.get('csrf',''),session['csrf']):abort(403)
    try:ticker=symbol(request.form.get('symbol'))
    except ValueError as e:return jsonify(error=str(e)),400
    if not start(ticker,request.form.get('force')=='1'):return jsonify(error='Another lookup is updating. Try again shortly.'),409
    return '',202

@stocks.route('/history',methods=['GET','POST'])
def history():
    import stock_history
    values=request.form if request.method=='POST' else request.args
    try:ticker=symbol(values.get('symbol'))
    except ValueError as e:return jsonify(error=str(e)),400
    span=values.get('span','3m')
    if span not in stock_history.RANGES:return jsonify(error='Choose a supported time range.'),400
    if request.method=='POST':
        if not session.get('csrf') or not secrets.compare_digest(request.form.get('csrf',''),session['csrf']):abort(403)
        if not stock_history.start(database(),ticker,span,values.get('force')=='1'):return jsonify(error='Another chart is updating. Try again shortly.'),409
        return '',202
    data=stock_history.read(database(),ticker,span)
    if not data['points'] and span=='3m':data['points']=read(ticker)['points']
    return jsonify(data)
