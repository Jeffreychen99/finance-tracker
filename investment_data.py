from mover_rankings import rankings
"""Private holdings snapshots and explicit, auditable exposure estimates."""
import json,math,re,sqlite3
from collections import defaultdict
from datetime import datetime,timezone
from connect_plaid import post
from plaid_store import items,institution_name,locked

ASSETS=['Equity','Bonds','Cash','Other','Unknown']
from investment_regions import REGIONS, region_for_country

def account_display(institution,account):
    provider=next((short for needle,short in [('interactive brokers','IBKR'),('charles schwab','Schwab'),('fidelity','Fidelity')] if needle in institution.lower()),institution)
    subtype=(account.get('subtype') or '').lower()
    kind={'401k':'401(k)','403b':'403(b)','457b':'457(b)','ira':'IRA','roth':'Roth IRA','brokerage':'Brokerage'}.get(subtype,subtype.title() or 'Investment account')
    raw=account.get('name') or account.get('official_name') or ''
    if provider=='IBKR' and subtype=='brokerage':label='Brokerage'
    elif re.search(r'\b(joint|jt)\b',raw,re.I):label='Joint brokerage'
    elif subtype=='roth':label='Roth IRA'
    elif subtype=='ira':label='Contributory IRA' if 'contributory' in raw.lower() else 'IRA'
    elif subtype in ('401k','403b','457b'):
        employer=re.split(r'401\s*\(?K|403\s*\(?B|457\s*\(?B',raw,flags=re.I)[0]
        employer=re.sub(r'[,\s]+(?:INC\.?|PLAN|FMTC CUSTODIAN).*$', '',employer,flags=re.I).strip(' ,')
        if employer.isupper():employer=employer.title()
        label=(employer+' · ' if employer and employer.lower() not in ('investment','retirement') else '')+kind
    elif raw.lower() in ('individual','brokerage','investment',''):label='Individual brokerage' if subtype=='brokerage' else kind
    else:label=raw
    return provider+' · '+label

TECH_BUSINESSES=frozenset(('Technology','Broad technology','Semiconductors','Software & IT services','Hardware & electronics','Cybersecurity','AI applications','AI & data-center infrastructure','Internet & digital platforms'))

def broad_group(label):
    if label in TECH_BUSINESSES:return 'Technology'
    text=label.lower()
    groups=[('Healthcare',('health','medical','pharma','biotech','hospital')),
            ('Technology',('technology','software','semiconductor','computer','electronic')),
            ('Financial services',('finance','financial','bank','insurance','investment manager','credit')),
            ('Consumer goods & services',('retail','restaurant','apparel','consumer','food','beverage','automotive','hotel','leisure')),
            ('Industrials & transport',('industrial','machinery','aerospace','transport','railroad','airline','trucking')),
            ('Energy',('energy','oil','gas exploration')),
            ('Materials',('material','mining','metal','chemical','paper')),
            ('Real estate',('real estate','reit')),
            ('Utilities',('utilities','electric utility','water supply')),
            ('Communications',('communication','telecom','broadcast','media'))]
    if label in ('Cash','Unknown','Fund look-through unknown'):return label
    return next((name for name,words in groups if any(word in text for word in words)),'Other businesses')

# Display groups describe a primary business, not all overlapping investment themes.
BUSINESS_OVERRIDES={
    'PANW':('Cybersecurity','https://www.paloaltonetworks.com/'),
    'VRT':('AI & data-center infrastructure','https://www.vertiv.com/en-us/solutions/ai-hub/design/infrastructure-designed-to-move-as-one/'),
    'TEM':('AI applications','https://www.tempus.com/'),
}

def business_area(holding):
    label=holding['label'];sector=label['sector'];industry=label['industry']
    if sector in ('Cash','Unknown','Fund look-through unknown'):return sector
    if holding['ticker'] in BUSINESS_OVERRIDES:return BUSINESS_OVERRIDES[holding['ticker']][0]
    text=(industry+' '+sector).lower()
    if 'aerospace' in text or 'defense' in text:return 'Industrials & transport'
    if 'semiconductor' in text:return 'Semiconductors'
    if 'cybersecurity' in text or 'cyber security' in text:return 'Cybersecurity'
    if 'artificial intelligence' in text:return 'AI applications'
    if broad_group(sector)=='Technology':
        if 'internet' in industry.lower():return 'Internet & digital platforms'
        if 'software' in text or 'information technology services' in text:return 'Software & IT services'
        return 'Hardware & electronics'
    return broad_group(industry) if broad_group(industry)!='Other businesses' else broad_group(sector)

def business_breakdown(holdings,gross):
    values=defaultdict(float)
    for h in holdings:values[business_area(h)]+=abs(h['value'])
    small={name:value for name,value in values.items() if gross and value/gross<.01 and name not in ('Cash','Unknown','Fund look-through unknown')}
    for name in small:del values[name]
    if small:values['Other']=sum(small.values())
    return sorted(values.items(),key=lambda x:(x[0]=='Cash',-x[1])),sorted(small.items(),key=lambda x:-x[1])

def remember_prices(c, item, data):
    for h in data.get('holdings',[]):
        price=h.get('institution_price');day=(h.get('institution_price_as_of') or h.get('institution_price_datetime') or '')[:10]
        if not day or not isinstance(price,(int,float)) or not math.isfinite(price):continue
        currency=h.get('iso_currency_code') or h.get('unofficial_currency_code') or 'Unknown'
        c.execute('INSERT OR REPLACE INTO investment_prices VALUES(?,?,?,?,?,?)',(item,h['account_id'],h['security_id'],currency,day,price))

from request_cache import once_per_request
@once_per_request
def init(c):
    c.execute('CREATE TABLE IF NOT EXISTS investment_snapshots(item_id TEXT PRIMARY KEY,name TEXT,data TEXT,updated TEXT,error TEXT)')
    c.execute('CREATE TABLE IF NOT EXISTS investment_prices(item TEXT,account TEXT,security TEXT,currency TEXT,day TEXT,price REAL,PRIMARY KEY(item,account,security,currency,day))')
    c.execute('CREATE TABLE IF NOT EXISTS investment_labels(security_key TEXT PRIMARY KEY,data TEXT)')

def sync(db):
    from concurrent.futures import ThreadPoolExecutor
    def update(item):
        with sqlite3.connect(db,timeout=30) as c:
            name=institution_name(item)
            try:
                info=post('/item/get',{'access_token':item['access_token']})['item']
                products=set(info.get('consented_products') or [])|set(info.get('billed_products') or [])|set(info.get('available_products') or [])
                if 'investments' not in products and not any(x in name.lower() for x in ('schwab','interactive','fidelity')):return
                data=post('/investments/holdings/get',{'access_token':item['access_token']})
                if not all(isinstance(data.get(k),list) for k in ('holdings','securities','accounts')):raise ValueError()
                with c:
                    previous=c.execute('SELECT data,updated FROM investment_snapshots WHERE item_id=?',(item['item_id'],)).fetchone()
                    if previous and previous[0]:remember_prices(c,item['item_id'],json.loads(previous[0]))
                    remember_prices(c,item['item_id'],data)
                    import investment_performance
                    if previous and previous[0] and previous[1]:investment_performance.record(c,item['item_id'],json.loads(previous[0]),previous[1])
                    investment_performance.record(c,item['item_id'],data,datetime.now(timezone.utc).isoformat())
                    c.execute('INSERT INTO investment_snapshots VALUES(?,?,?,?,?) ON CONFLICT(item_id) DO UPDATE SET name=excluded.name,data=excluded.data,updated=excluded.updated,error=excluded.error',(item['item_id'],name,json.dumps({k:data[k] for k in ('holdings','securities','accounts')}),datetime.now(timezone.utc).isoformat(),''))
                investment_performance.sync(c,item,post)
            except Exception as e:
                # Only expose known Plaid codes, never response bodies or credentials.
                match=re.fullmatch(r'Plaid ([A-Z_]+)',str(e))
                code=match.group(1) if match else 'FETCH_FAILED'
                with c:c.execute("INSERT INTO investment_snapshots VALUES(?,?,NULL,NULL,?) ON CONFLICT(item_id) DO UPDATE SET error=excluded.error",(item['item_id'],name,code))
    with locked('investments.lock'):
        with sqlite3.connect(db,timeout=30) as c:init(c)
        connected=list({i['item_id']:i for i in items()}.values())
        if connected:
            with ThreadPoolExecutor(max_workers=min(3,len(connected))) as pool:list(pool.map(update,connected))

def classification(security):
    name=(security.get('name') or '').lower();kind=security.get('type') or ''
    asset='Unknown';region='Unknown';sp=None;china=None
    if security.get('is_cash_equivalent') or kind=='cash':asset='Cash'
    elif kind=='equity':asset='Equity'
    elif kind=='fixed income':asset='Bonds'
    elif kind in ('derivative','cryptocurrency','other'):asset='Other'
    fund=kind in ('etf','mutual fund')
    if fund and re.search(r'\b(s&p|s & p|standard & poor.s)\s*500\b',name) and not re.search(r'\b(inverse|short|leveraged|2x|3x|option|covered|buffer)\b',name):
        asset='Equity';region='US';sp=100;china=0
    if fund and re.search(r'\bchina\b',name):region='China';china=100
    if fund and re.search(r'\b(bond|treasury|fixed income)\b',name):asset='Bonds'
    if fund and re.search(r'\b(equity|stock)\b',name):asset='Equity'
    if asset=='Cash':region='Not applicable';sp=0;china=0
    return {'asset':asset,'region':region,'sector':('Cash' if asset=='Cash' else 'Fund look-through unknown' if fund else security.get('sector') or 'Unknown'),'industry':('Cash' if asset=='Cash' else 'Fund look-through unknown' if fund else security.get('industry') or 'Unknown'),'sp':sp,'china':china,'source':'Plaid type/sector and fund-name estimates; editable'}

from request_cache import memoize
@memoize
def report(c,currency='USD'):
    init(c)
    import investment_regions
    investment_regions.init(c)
    countries={ticker:(country,url) for ticker,country,url in c.execute('SELECT ticker,country,url FROM investment_countries')}
    import account_names
    nicknames=account_names.mapping(c)
    overrides={key:json.loads(data) for key,data in c.execute('SELECT security_key,data FROM investment_labels')}
    price_history=defaultdict(list)
    for item,account,security,cur,day,price in c.execute('SELECT item,account,security,currency,day,price FROM investment_prices ORDER BY day DESC'):
        price_history[(item,account,security,cur)].append((day,price))
    holdings=[];statuses=[];currencies=set();missing=0;account_totals={};movement=0;covered=0;movement_dates=set();price_moves=[]
    for item,name,raw,updated,error in c.execute('SELECT * FROM investment_snapshots ORDER BY name'):
        statuses.append({'name':name,'updated':updated,'error':error})
        if not raw:continue
        data=json.loads(raw);securities={s['security_id']:s for s in data['securities']};accounts={a['account_id']:a for a in data['accounts']}
        for h in data['holdings']:
            sec=securities.get(h['security_id'],{});acc=accounts.get(h['account_id'],{})
            cur=h.get('iso_currency_code') or h.get('unofficial_currency_code') or 'Unknown'
            currencies.add(cur)
            if cur!=currency:continue
            value=h.get('institution_value')
            if not isinstance(value,(float,int)) or not math.isfinite(value):missing+=1;continue
            account_key=(item,h['account_id'])
            if account_key not in account_totals:account_totals[account_key]={'id':h['account_id'],'nickname':nicknames.get(h['account_id'],''),'name':nicknames.get(h['account_id']) or account_display(name,acc),'value':0,'stale':bool(error)}
            account_totals[account_key]['value']+=value
            price=h.get('institution_price');quantity=h.get('quantity')
            day=(h.get('institution_price_as_of') or h.get('institution_price_datetime') or '')[:10]
            previous=next((row for row in price_history[(item,h['account_id'],h['security_id'],cur)] if row[0]<day),None) if day else None
            # Compare prices at current quantity: deposits and purchases are not returns.
            if not error and sec.get('type')=='equity' and previous and all(isinstance(x,(int,float)) and math.isfinite(x) for x in (price,quantity)) and abs(value-price*quantity)<max(.01,abs(value)*.001):
                price_moves.append({'key':sec.get('isin') or sec.get('cusip') or item+':'+h['security_id'],'ticker':sec.get('ticker_symbol') or sec.get('name') or 'Unknown','value':(price-previous[1])*quantity,'covered':abs(value),'start':previous[0],'end':day,'percent':100*(price/previous[1]-1) if previous[1]>0 else None})
            key=sec.get('isin') or sec.get('cusip') or item+':'+h['security_id']
            label=classification(sec)
            country=countries.get(sec.get('ticker_symbol')) if sec.get('type')=='equity' else None
            if country:
                label['region']=region_for_country(country[0])
                label['country']=country[0];label['country_source']=country[1]
            label.update(overrides.get(key,{}))
            holdings.append({'key':key,'account_id':h['account_id'],'name':sec.get('name') or 'Unknown security','ticker':sec.get('ticker_symbol') or '—','account':nicknames.get(h['account_id']) or account_display(name,acc),'value':value,'quantity':h.get('quantity'),'price_date':h.get('institution_price_as_of') or h.get('institution_price_datetime') or sec.get('close_price_as_of') or 'Not supplied','type':sec.get('type'),'label':label})
    holdings.sort(key=lambda h:-abs(h['value']))
    net=sum(h['value'] for h in holdings);gross=sum(abs(h['value']) for h in holdings)
    exposures={dimension:defaultdict(float) for dimension in ('asset','region','sector','industry')}
    for h in holdings:
        for dim in exposures:exposures[dim][h['label'][dim]]+=abs(h['value'])
    summaries={k:sorted(v.items(),key=lambda pair:-pair[1]) for k,v in exposures.items()}
    grouped={dim:defaultdict(float) for dim in ('sector','industry')}
    for dim in grouped:
        for label,value in summaries[dim]:grouped[dim][(label if label in ('Government bonds','Corporate bonds','Bonds') else broad_group(label))]+=value
    grouped={dim:sorted(values.items(),key=lambda x:(x[0]=='Cash',-x[1])) for dim,values in grouped.items()}
    # Use one interval: latest ending date, then the interval covering most value.
    intervals=defaultdict(float)
    for move in price_moves:intervals[(move['end'],move['start'])]+=move['covered']
    interval=max(intervals,key=lambda pair:(pair[0],intervals[pair],pair[1])) if intervals else None
    movers={}
    for move in price_moves:
        if (move['end'],move['start'])!=interval:continue
        movement+=move['value'];covered+=move['covered']
        if move['key'] not in movers:movers[move['key']]=dict(move,value=0)
        movers[move['key']]['value']+=move['value']
    movement_dates=[(interval[1],interval[0])] if interval else []
    for move in movers.values():
        holding=next((h for h in holdings if h['key']==move['key']),None)
        if holding:
            move['name']=re.split(r'\s+-\s+|,|\s+(?:Inc\.?|Corp(?:oration)?\.?|Ltd\.?|plc)\b',holding['name'],maxsplit=1,flags=re.I)[0].strip()
            move['business']=business_area(holding)
        else:move['name']=move['ticker'];move['business']='Unknown'
    import fund_allocations
    contributors={}
    business_areas,business_other,fund_gaps,fund_sources=fund_allocations.breakdown(c,holdings,gross,contributors)
    summaries['sector']=[(k,v) for k,v in business_areas if k!='Other']+business_other
    sector_groups=defaultdict(float)
    for label,value in summaries['sector']:
        sector_groups['Unmapped remainder' if label=='Unmapped remainder' else (label if label in ('Government bonds','Corporate bonds','Bonds') else broad_group(label))]+=value
    grouped['sector']=sorted(sector_groups.items(),key=lambda x:-x[1])
    themes={k:{'value':sum(abs(h['value'])*(h['label'][k] or 0)/100 for h in holdings),'unknown':sum(abs(h['value']) for h in holdings if h['label'][k] is None)} for k in ('sp','china')}
    import business_hierarchy
    business_groups=business_hierarchy.build(summaries['sector'],fund_gaps,contributors)
    return {'business_chart_groups':[{k:g[k] for k in ('name','value','color')} for g in business_groups],'business_groups':business_groups,'accounts':sorted(account_totals.values(),key=lambda a:-a['value']),'fund_gaps':fund_gaps,'fund_sources':fund_sources,'business_areas':business_areas,'business_other':business_other,'grouped':grouped,'movement':{'value':movement,'covered':covered,'dates':sorted(movement_dates),**rankings(movers.values())},'holdings':holdings,'statuses':statuses,'currencies':sorted(currencies|{currency}),'currency':currency,'net':net,'gross':gross,'exposures':summaries,'themes':themes,'missing':missing,'complex':any(h['value']<0 or h['type']=='derivative' for h in holdings)}
