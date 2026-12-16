"""Account-value history and cash-flow-adjusted estimates; ambiguous flows need review."""
import json,math,re
from datetime import date,datetime,timezone,timedelta
from collections import defaultdict

def init(c):
    c.execute('CREATE TABLE IF NOT EXISTS portfolio_history(item TEXT,account TEXT,currency TEXT,day TEXT,value REAL,PRIMARY KEY(item,account,currency,day))')
    c.execute('CREATE TABLE IF NOT EXISTS investment_activity(id TEXT PRIMARY KEY,item TEXT,account TEXT,day TEXT,currency TEXT,data TEXT)')
    c.execute('CREATE TABLE IF NOT EXISTS investment_activity_status(item TEXT PRIMARY KEY,start TEXT,end TEXT,checked TEXT,error TEXT)')
    c.execute('CREATE TABLE IF NOT EXISTS investment_flow_overrides(id TEXT PRIMARY KEY,flow REAL NOT NULL)')

def record(c,item,data,stamp):
    init(c);day=stamp[:10]
    for a in data['accounts']:
        balances=a.get('balances') or {};value=balances.get('current');currency=balances.get('iso_currency_code')
        # Use total account value, not holdings plus cash (which can double count cash).
        if currency and isinstance(value,(int,float)) and math.isfinite(value):
            c.execute('INSERT OR REPLACE INTO portfolio_history VALUES(?,?,?,?,?)',(item,a['account_id'],currency,day,value))

def sync(c,item,post):
    init(c);identifier=item['item_id'];end=date.today().isoformat()
    start=c.execute('SELECT min(day) FROM portfolio_history WHERE item=?',(identifier,)).fetchone()[0] or end
    records=[];offset=0
    try:
        while True:
            result=post('/investments/transactions/get',{'access_token':item['access_token'],'start_date':start,'end_date':end,'options':{'count':500,'offset':offset}})
            page=result['investment_transactions'];total=result['total_investment_transactions']
            if not isinstance(page,list) or (not page and offset<total):raise ValueError()
            records.extend(page);offset+=len(page)
            if offset>=total:break
            if offset>50000:raise ValueError()
        with c:
            c.execute('DELETE FROM investment_activity WHERE item=? AND day>=? AND day<=?',(identifier,start,end))
            for tx in records:
                c.execute('INSERT OR REPLACE INTO investment_activity VALUES(?,?,?,?,?,?)',(tx['investment_transaction_id'],identifier,tx['account_id'],tx['date'],tx.get('iso_currency_code') or tx.get('unofficial_currency_code') or 'Unknown',json.dumps(tx)))
            c.execute('INSERT OR REPLACE INTO investment_activity_status VALUES(?,?,?,?,?)',(identifier,start,end,datetime.now(timezone.utc).isoformat(),''))
    except Exception as e:
        code=str(e) if re.fullmatch(r'Plaid [A-Z_]+',str(e)) else 'Activity unavailable'
        c.execute("INSERT INTO investment_activity_status VALUES(?,?,?,?,?) ON CONFLICT(item) DO UPDATE SET error=excluded.error",(identifier,start,end,None,code))

def flow(tx):
    kind=tx.get('type');sub=tx.get('subtype');amount=tx.get('amount')
    if not isinstance(amount,(int,float)) or not math.isfinite(amount):return None
    if sub=='contribution':return abs(amount) # Includes contribution combined with purchase.
    if kind=='cash' and sub=='deposit':return -amount if amount<=0 else None
    if kind=='cash' and sub=='withdrawal':return -amount if amount>=0 else None
    if kind=='transfer' or sub in ('transfer','adjustment','distribution','send','request'):return None
    if kind in ('buy','sell','fee','cancel'):return 0
    if kind=='cash' and sub in ('dividend','qualified dividend','non-qualified dividend','interest','long-term capital gain','short-term capital gain','tax','tax withheld','dividend reinvestment','interest reinvestment','return of principal'):return 0
    return None

def interval(start,end,begin,finish,flows):
    days=(date.fromisoformat(end)-date.fromisoformat(start)).days
    net=sum(value for _,value in flows);gain=finish-begin-net
    weighted=sum(value*(date.fromisoformat(end)-date.fromisoformat(day)).days/days for day,value in flows) if days else 0
    denominator=begin+weighted
    return {'flow':net,'gain':gain,'percent':100*gain/denominator if denominator>0 else None}

def report(c,currency='USD'):
    init(c);by_day=defaultdict(dict);overrides=dict(c.execute('SELECT id,flow FROM investment_flow_overrides'))
    for item,account,day,value in c.execute('SELECT item,account,day,value FROM portfolio_history WHERE currency=? ORDER BY day',(currency,)):by_day[day][(item,account)]=value
    statuses={item:(start,end,error) for item,start,end,_,error in c.execute('SELECT * FROM investment_activity_status')}
    transactions=[(tid,item,account,day,json.loads(raw)) for tid,item,account,day,raw in c.execute('SELECT id,item,account,day,data FROM investment_activity WHERE currency=?',(currency,))]
    unresolved=[];rows=[];previous=None
    for day,accounts in sorted(by_day.items()):
        row={'day':day,'value':sum(accounts.values()),'gain':None,'flow':None,'percent':None,'reason':'Starting snapshot'}
        if previous:
            start,old=previous;reason='';flows=[]
            if set(old)!=set(accounts):reason='Account coverage changed'
            elif any(item not in statuses or statuses[item][2] or statuses[item][0]>start or statuses[item][1]<day for item,_ in accounts):reason='Investment activity coverage incomplete'
            else:
                for tid,item,account,txday,tx in transactions:
                    if (item,account) not in accounts or not start<txday<=day:continue
                    value=overrides.get(tid,flow(tx))
                    if value is None:
                        reason='Unclassified money movement'
                        unresolved.append({'id':tid,'day':txday,'name':tx.get('name') or tx.get('subtype') or 'Transfer','amount':tx.get('amount')})
                    else:flows.append((txday,value))
            if not reason:row.update(interval(start,day,sum(old.values()),sum(accounts.values()),flows))
            row['reason']=reason
        rows.append(row);previous=(day,accounts)
    valid=len(rows)>1 and all(r['percent'] is not None and not r['reason'] for r in rows[1:])
    cumulative=None
    if valid:
        factor=1
        for r in rows[1:]:factor*=1+r['percent']/100
        cumulative={'start':rows[0]['day'],'end':rows[-1]['day'],'gain':sum(r['gain'] for r in rows[1:]),'contributions':sum(r['flow'] for r in rows[1:]),'percent':100*(factor-1)}
    return {'cumulative':cumulative,'rows':rows[-90:],'unresolved':list({r['id']:r for r in unresolved}.values()),'statuses':[{'item':i,'error':s[2]} for i,s in statuses.items() if s[2]],'currency':currency,'overrides':[{'id':tid,'day':day,'name':tx.get('name') or 'Money movement','flow':overrides[tid]} for tid,item,account,day,tx in transactions if tid in overrides]}
