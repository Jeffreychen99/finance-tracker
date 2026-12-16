"""Deterministic comparisons; never infer causality from before/after values."""
from datetime import date,timedelta
from statistics import mean
import calendar,budget

def months_before(month,n=3):
    d=date.fromisoformat(month+'-01');result=[]
    for _ in range(n):d=(d-timedelta(days=1)).replace(day=1);result.append(d.isoformat()[:7])
    return result

def spending(c,month,day=None):
    r=budget.report(c,month)
    if day is None:return {'Total spending':r['total'],**{row['name']:row['actual'] for row in r['rows']}}
    end=month+'-'+str(min(day,calendar.monthrange(*map(int,month.split('-')))[1])).zfill(2)
    values={'Total spending':0,**{k:0 for k in budget.DEFAULTS}}
    for cat,sub,desc,amount in c.execute('SELECT category,subcategory,description,amount FROM budget_transactions WHERE pending=0 AND excluded=0 AND amount>0 AND date>=? AND date<=?',(month+'-01',end)):
        values[budget.group(cat,sub,desc)]+=amount
    # Category credits carry a spending month, not a spending day: don't pretend
    # their eventual month allocation was known earlier in the month.
    from reimbursements import category_credits
    for category,value in category_credits(c,month):values[category]-=value
    values['Total spending']=sum(v for k,v in values.items() if k!='Total spending')
    return values

def baseline(c,metric,month):
    from income_data import report as income_report
    history=[]
    for m in months_before(month):
        if c.execute('SELECT count(*) FROM transactions WHERE date LIKE ? AND pending=0',(m+'%',)).fetchone()[0]:
            history.append(spending(c,m)[metric] if metric!='Recorded wages' else income_report(c,m)['wages'])
    return mean(history) if history else None

def current_metric(c,metric,month):
    if metric in ('Technology share %','Accessible cash'):
        if metric=='Accessible cash':
            import wealth
            return wealth.report(c)['liquid']
        import investment_data
        p=investment_data.report(c)
        return 100*dict(p['grouped']['sector']).get('Technology',0)/p['gross'] if p['gross'] else None
    return spending(c,month).get(metric)

def report(c,month):
    import income_data,feedback
    current=month==date.today().isoformat()[:7];day=date.today().day if current else None
    actual=spending(c,month,day);comparisons=[]
    periods=[m for m in months_before(month) if c.execute('SELECT count(*) FROM transactions WHERE date LIKE ? AND pending=0',(m+'%',)).fetchone()[0]]
    prior=[spending(c,m,day) for m in periods]
    for metric,value in actual.items():
        old=mean([p[metric] for p in prior]) if prior else None
        comparisons.append({'name':metric,'actual':value,'baseline':old,'change':value-old if old is not None else None})
    complete=[{'month':m,'spend':spending(c,m)['Total spending'],'wages':income_data.report(c,m)['wages']} for m in reversed(periods)]
    feedback.init(c);actions=[]
    for key,title,updated,metric,old,base_month,tab in c.execute("SELECT key,title,updated,metric,baseline,baseline_month,tab FROM recommendation_feedback WHERE status='done'"):
        after=(date.fromisoformat(updated[:10]).replace(day=1)+timedelta(days=32)).replace(day=1).isoformat()[:7]
        if metric in ('Technology share %','Accessible cash'):
            value=current_metric(c,metric,month);note='Latest saved snapshot; compare valuation dates. Not a return or proof of an action’s effect.'
        elif after>=date.today().isoformat()[:7]:value=None;note='Waiting for the first complete calendar month after completion ('+after+').'
        else:
            value=spending(c,after).get(metric) if c.execute('SELECT count(*) FROM transactions WHERE date LIKE ? AND pending=0',(after+'%',)).fetchone()[0] else None
            note='First complete month after completion: '+after+'. Available transactions only; other changes can explain the difference.'
        actions.append({'tab':tab,'title':title,'metric':metric,'before':old,'after':value,'change':value-old if old is not None and value is not None else None,'note':note})
    return {'rows':comparisons,'periods':periods,'partial':current,'complete':complete,'actions':actions}
