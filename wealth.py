"""Deduplicated account balances, ownership and locally earmarked cash."""
import json,math,re
from datetime import date,datetime,timezone
RETIREMENT={'401k','403b','457b','401a','ira','roth','roth 401k','sep ira','simple ira','pension','profit sharing plan','keogh','rrsp','rrif'}
from request_cache import once_per_request
@once_per_request
def init(c):
    c.execute('CREATE TABLE IF NOT EXISTS wealth_settings(account TEXT PRIMARY KEY,share REAL,bucket TEXT)')
    c.execute('CREATE TABLE IF NOT EXISTS manual_wealth(id TEXT PRIMARY KEY,name TEXT,kind TEXT,value REAL,currency TEXT,as_of TEXT,share REAL,active INTEGER)')
    c.execute('CREATE TABLE IF NOT EXISTS cash_reserves(id TEXT PRIMARY KEY,name TEXT,kind TEXT,target REAL,allocated REAL,due TEXT,active INTEGER)')
def finite(value):return isinstance(value,(int,float)) and math.isfinite(value)
from request_cache import memoize
@memoize
def report(c,currency='USD'):
    init(c);found={};warnings=[];cash_reports={}
    import account_names
    names=account_names.mapping(c)
    def add(item,name,data,stamp,error,invest=False):
        for a in data.get('accounts',[]):
            aid=a['account_id'];key=item+':'+aid
            b=a.get('balances') or {};cur=b.get('iso_currency_code') or b.get('unofficial_currency_code') or 'Unknown'
            typ=a.get('type') or '';sub=(a.get('subtype') or '').lower();value=b.get('current')
            holdings=[h for h in data.get('holdings',[]) if h['account_id']==aid and (h.get('iso_currency_code') or h.get('unofficial_currency_code'))==currency]
            securities={s['security_id']:s for s in data.get('securities',[])}
            fallback=False
            if not finite(value) and holdings and all(finite(h.get('institution_value')) for h in holdings):value=sum(h['institution_value'] for h in holdings);cur=currency;fallback=True
            bucket='retirement' if sub in RETIREMENT else 'debt' if typ in ('credit','loan') else 'cash' if typ=='depository' else 'taxable' if typ=='investment' else 'illiquid'
            share=100.0
            # Cash and total valuation have independent sources and timestamps.
            # Investment available balances can include buying power; use explicit cash holdings.
            cash=None;cash_source=None
            if cur==currency and bucket=='cash' and finite(value):
                cash=value;cash_source='Reported bank balance'
            elif invest and bucket in ('taxable','retirement'):
                cash_holdings=[h for h in holdings if securities.get(h.get('security_id'),{}).get('type')=='cash' or securities.get(h.get('security_id'),{}).get('is_cash_equivalent')]
                if cash_holdings and all(finite(h.get('institution_value')) for h in cash_holdings):
                    cash=sum(h['institution_value'] for h in cash_holdings);cash_source='Reported cash holdings'
            if cash_source and (key not in cash_reports or (stamp or '') >= (cash_reports[key]['cash_as_of'] or '')):
                cash_reports[key]={'cash':cash,'cash_source':cash_source,'cash_as_of':stamp,'cash_error':error}
            if key in found and (found[key]['as_of'] or '')>(stamp or ''):continue
            from investment_data import account_display
            found[key]={'id':key,'account_id':aid,'nickname':names.get(aid,''),'name':names.get(aid) or account_display(name,a),'institution':name,'kind':typ,'bucket':bucket,'share':share,'value':value,'currency':cur,'cash':cash,'as_of':stamp,'error':error,'manual':False,'fallback':fallback}
    if c.execute("SELECT 1 FROM sqlite_master WHERE name='account_snapshots'").fetchone():
        for item,name,raw,stamp,error in c.execute('SELECT * FROM account_snapshots'):add(item,name,{'accounts':json.loads(raw or '[]')},stamp,error)
    if c.execute("SELECT 1 FROM sqlite_master WHERE name='investment_snapshots'").fetchone():
        for item,name,raw,stamp,error in c.execute('SELECT * FROM investment_snapshots WHERE data IS NOT NULL'):add(item,name,json.loads(raw),stamp,error,True)
    for key,row in found.items():
        row.update(cash_reports.get(key,{'cash':None,'cash_source':None,'cash_as_of':None,'cash_error':''}))
    for ident,name,kind,value,cur,stamp,share,active in c.execute('SELECT * FROM manual_wealth WHERE active=1'):
        found['manual:'+ident]={'id':ident,'name':name,'kind':kind,'bucket':kind,'share':share,'value':value,'currency':cur,'cash':value if kind=='cash' else None,'cash_source':'Manual entry' if kind=='cash' else None,'cash_as_of':stamp,'cash_error':'','as_of':stamp,'error':'','manual':True,'fallback':False}
    totals={k:0 for k in ('cash','taxable','retirement','illiquid','debt')};liquid=0;retirement_cash=0;rows=[]
    for row in found.values():
        row['included']=row['share'] is not None and finite(row['value']) and row['currency']==currency
        row['owned']=None;row['stale']=True
        if row['as_of']:
            try:row['stale']=(date.today()-date.fromisoformat(row['as_of'][:10])).days>7
            except ValueError:pass
        if row['included']:
            row['owned']=row['value']*row['share']/100
            totals[row['bucket']]+=row['owned']
        else:
            reasons=[]
            if row['share'] is None:reasons.append('set your ownership percentage in Accounts to include your share')
            if not finite(row['value']):reasons.append('no balance is available; refresh or add a manual valuation')
            if row['currency']!=currency:reasons.append('its '+str(row['currency'])+' balance is not converted to '+currency)
            warnings.append(row['name']+' is excluded from the cash and asset totals: '+'; '.join(reasons)+'.')
        if finite(row['cash']) and (not row['manual'] or row['currency']==currency):
            owned_cash=row['cash']*(row['share']/100 if row['manual'] else 1)
            if row['bucket']=='retirement':retirement_cash+=owned_cash
            elif row['bucket'] in ('cash','taxable'):liquid+=owned_cash
        if row['bucket'] in ('cash','taxable','retirement') and row['cash'] is None:
            warnings.append(row['name']+': cash unavailable; not counted in cash totals.')
        if row['stale'] or row['error']:warnings.append(row['name']+': saved valuation is stale or its latest fetch failed.')
        rows.append(row)
    reserves=[dict(zip(('id','name','kind','target','allocated','due'),r)) for r in c.execute('SELECT id,name,kind,target,allocated,due FROM cash_reserves WHERE active=1')]
    allocated=sum(r['allocated'] for r in reserves)
    for r in reserves:r['gap']=max(0,r['target']-r['allocated'])
    return {'currency':currency,'rows':sorted(rows,key=lambda r:r['name']),'totals':totals,'net':sum(v for k,v in totals.items() if k!='debt')-totals['debt'],'liquid':liquid,'retirement_cash':retirement_cash,'reserves':reserves,'allocated':allocated,'unassigned':liquid-allocated,'after_debt':liquid-allocated-max(0,totals['debt']),'warnings':warnings,'archived_reserves':[dict(zip(('id','name','kind','target','allocated','due'),r)) for r in c.execute('SELECT id,name,kind,target,allocated,due FROM cash_reserves WHERE active=0')],'archived':[dict(zip(('id','name'),r)) for r in c.execute('SELECT id,name FROM manual_wealth WHERE active=0')]}
