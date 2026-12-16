"""Editable spending guidance based on take-home income, not account transfers."""
import calendar
import json
import re
from datetime import date, timedelta
from statistics import median

DEFAULTS={'Rent / mortgage':30,'Utilities':5,'Groceries':7,'Transport':5,'Health / insurance':3,'Dining / drinks':8,'Personal / other':22,'Taxes':0}

CATEGORY_CHOICES={
    'Rent / mortgage':('RENT_AND_UTILITIES','RENT_AND_UTILITIES_RENT'),
    'Utilities':('RENT_AND_UTILITIES','RENT_AND_UTILITIES_OTHER_UTILITIES'),
    'Groceries':('FOOD_AND_DRINK','FOOD_AND_DRINK_GROCERIES'),
    'Transport':('TRANSPORTATION','TRANSPORTATION_OTHER_TRANSPORTATION'),
    'Health / insurance':('MEDICAL','MEDICAL_OTHER_MEDICAL'),
    'Dining / drinks':('FOOD_AND_DRINK','FOOD_AND_DRINK_RESTAURANT'),
    'Personal / other':('PERSONAL_CARE','PERSONAL_CARE_OTHER_PERSONAL_CARE'),
    'Taxes':('GOVERNMENT_AND_NON_PROFIT','GOVERNMENT_AND_NON_PROFIT_TAX_PAYMENT'),
}

def tax_payment(category, subcategory, description):
    return bool(re.search(r'(^|_)(TAX|TAXES)(_|$)', subcategory or '')) or bool(re.search(r'\b(irs|tax|taxes|ftb|franchise tax board|usataxpymt)\b',description or '',re.I))

def group(category, subcategory, description):
    if tax_payment(category,subcategory,description): return 'Taxes'
    if subcategory in ('RENT_AND_UTILITIES_RENT','LOAN_PAYMENTS_MORTGAGE_PAYMENT'): return 'Rent / mortgage'
    if category=='RENT_AND_UTILITIES': return 'Utilities'
    if subcategory=='FOOD_AND_DRINK_GROCERIES': return 'Groceries'
    if category=='FOOD_AND_DRINK': return 'Dining / drinks'
    if category=='TRANSPORTATION': return 'Transport'
    if category=='MEDICAL' or 'INSURANCE' in (subcategory or ''): return 'Health / insurance'
    return 'Personal / other'

def spending_detail(category, subcategory, description, merchant=''):
    """Clarify generic provider labels using explicit saved merchant details only."""
    detail=subcategory or ''
    prefix=(category or '')+'_'
    if detail.startswith(prefix):detail=detail[len(prefix):]
    detail=detail.replace('_',' ').strip().capitalize()
    generic=not detail or detail.lower().startswith('other') or detail.lower() in ('general','unknown')
    if generic:
        text=(description or '').lower()
        if 'chatgpt' in text:
            for token,label in [('subscr','ChatGPT subscriptions'),('credit','ChatGPT credits'),('reset','ChatGPT resets')]:
                if token in text:return label
            return 'ChatGPT'
        if re.search(r'\bscheduled payment\b',text):return 'Scheduled account payment'
        if (merchant or '').strip():return merchant.strip()
    return detail or 'Other expenses'

from request_cache import once_per_request
@once_per_request
def init(c):
    c.execute('CREATE TABLE IF NOT EXISTS category_labels(transaction_id TEXT PRIMARY KEY, category TEXT NOT NULL, subcategory TEXT NOT NULL)')
    c.execute('CREATE TABLE IF NOT EXISTS merchant_labels(merchant TEXT PRIMARY KEY, category TEXT NOT NULL, subcategory TEXT NOT NULL)')
    c.execute('CREATE TABLE IF NOT EXISTS transaction_events(transaction_id TEXT PRIMARY KEY, name TEXT NOT NULL)')
    c.execute('CREATE TABLE IF NOT EXISTS budget_settings(id INTEGER PRIMARY KEY, data TEXT)')
    c.execute('CREATE TABLE IF NOT EXISTS transaction_overrides(transaction_id TEXT PRIMARY KEY, excluded INTEGER NOT NULL)')
    c.execute('CREATE TABLE IF NOT EXISTS app_migrations(name TEXT PRIMARY KEY)')
    if not c.execute("SELECT 1 FROM app_migrations WHERE name='retire_trips'").fetchone():
        c.execute("INSERT OR REPLACE INTO category_labels SELECT transaction_id,'TRAVEL','TRAVEL_OTHER_TRAVEL' FROM transaction_events")
        c.execute("INSERT INTO app_migrations VALUES('retire_trips')")

    if not c.execute("SELECT 1 FROM app_migrations WHERE name='merge_personal_categories'").fetchone():
        for row_id,raw in c.execute('SELECT id,data FROM budget_settings').fetchall():
            cfg=json.loads(raw);targets=cfg['targets']
            targets['Personal / other']=sum(targets.pop(key,0) for key in ('Personal / other','Shopping / home','Entertainment / travel'))
            c.execute('UPDATE budget_settings SET data=? WHERE id=?',(json.dumps(cfg),row_id))
        if c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='category_reimbursements'").fetchone():
            c.execute("UPDATE category_reimbursements SET category='Personal / other' WHERE category IN ('Shopping / home','Entertainment / travel')")
        c.execute("INSERT INTO app_migrations VALUES('merge_personal_categories')")

def settings(c):
    init(c)
    row=c.execute('SELECT data FROM budget_settings WHERE id=1').fetchone()
    return json.loads(row[0]) if row else {'income':0,'targets':DEFAULTS.copy()}

from request_cache import memoize
@memoize
def report(c,month,today=None):
    today=today or date.today()
    from reimbursements import view
    view(c)
    cfg=settings(c)
    # Use only complete preceding calendar months; include zero-income months.
    try: year,mon=map(int,month.split('-'));start=date(year,mon,1)
    except (ValueError,TypeError): start=today.replace(day=1);month=start.isoformat()[:7]
    bases=[]; months=[]
    for _ in range(3):
        start=(start.replace(day=1)-timedelta(days=1)).replace(day=1)
        m=start.isoformat()[:7];months.append(m)
        from income_data import report as income_report
        if not cfg['income']:bases.append(income_report(c,m)['wages'])
    baseline=cfg['income'] or median(bases)
    spending={k:0 for k in DEFAULTS}
    subgroups={k:{} for k in DEFAULTS}
    for category,sub,desc,amount,merchant in c.execute("SELECT category,subcategory,description,amount,merchant FROM budget_transactions WHERE date LIKE ? AND pending=0 AND excluded=0 AND amount>0",(month+'%',)):
        label=group(category,sub,desc)
        spending[label]+=amount
        detail=spending_detail(category,sub,desc,merchant)
        subgroups[label][detail]=subgroups[label].get(detail,0)+amount
    from reimbursements import category_credits
    credits=dict(category_credits(c,month))
    for label,amount in credits.items():spending[label]-=amount
    rows=[]
    for name,percent in cfg['targets'].items():
        actual=spending[name];target=baseline*percent/100
        rows.append({'name':name,'children':[{'name':k,'value':v} for k,v in sorted(subgroups[name].items(),key=lambda x:-x[1])],'credit':credits.get(name,0),'percent':percent,'actual':actual,'target':target,'diff':actual-target,'actual_percent':100*actual/baseline if baseline else None,'width':max(0,min(100,actual/target*100)) if target else 0})
    rows.sort(key=lambda row:(-row['actual'],row['name']))
    palette=['#2563eb','#9333ea','#0891b2','#b45309','#4f46e5','#be185d','#0f766e','#64748b','#15803d']
    chart_groups=[{'name':r['name'],'value':max(0,r['actual']),'color':palette[list(DEFAULTS).index(r['name'])%len(palette)]} for i,r in enumerate(rows)]
    chart_total=sum(r['value'] for r in chart_groups)
    current=month==today.isoformat()[:7]
    total=sum(spending.values());available=baseline-total
    selected=date.fromisoformat(month+'-01')
    days=calendar.monthrange(selected.year,selected.month)[1]
    elapsed=today.day if current else (days if selected<today else 0)
    monthly_target=sum(row['target'] for row in rows)
    expected=monthly_target*elapsed/days
    scale=max(monthly_target,total,1)
    progress={'target':monthly_target,'expected':expected,'elapsed':elapsed,'days':days,
              'actual_width':max(0,100*total/scale),'target_width':100*monthly_target/scale,
              'expected_width':100*expected/scale,'difference':total-expected}
    return {'chart_groups':chart_groups,'chart_total':chart_total,'progress':progress,'rows':rows,'credits':credits,'income':baseline,'manual':bool(cfg['income']),'cfg':cfg,'months':', '.join(reversed(months)),'current':current,'total':total,'available':available,'reserve':baseline*(100-sum(cfg['targets'].values()))/100,'remaining_days':calendar.monthrange(today.year,today.month)[1]-today.day if current else None,'over':sorted([r for r in rows if r['diff']>0],key=lambda r:r['diff'],reverse=True),'review':c.execute("SELECT count(*) FROM budget_transactions WHERE date LIKE ? AND exclude_reason='Assumed internal transfer — review if external'",(month+'%',)).fetchone()[0]}
