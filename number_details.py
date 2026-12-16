"""On-demand explanations calculated from the same saved reports as the UI."""
import sqlite3
from flask import Blueprint,request,render_template,abort
from collections import defaultdict

numbers=Blueprint('numbers',__name__)

def explanation(c,metric,month,currency='USD',account=''):
    import income_data,budget,investment_data,wealth
    from reimbursements import view,category_credits
    view(c)
    rows=[];note='';unit='USD'
    if metric in ('income','spend','net','excluded','budget','pace','guide'):
        income=income_data.report(c,month,account)
        expenses=c.execute("SELECT date,COALESCE(NULLIF(merchant,''),description),account_name,amount FROM budget_transactions WHERE pending=0 AND excluded=0 AND amount>0 AND date LIKE ? AND (?='' OR account_id=?) ORDER BY amount DESC",(month+'%',account,account)).fetchall()
        credits=category_credits(c,month,account)
        spent=sum(x[3] for x in expenses)-sum(x[1] for x in credits)
        title={'income':'Income','spend':'Spending','net':'Income minus spending','excluded':'Excluded transfers','budget':'Full-month target','pace':'Planned spending so far','guide':'Spending after reimbursements'}[metric]
        if metric=='income':
            rows=[{'name':r[2],'detail':r[1],'value':r[3]} for r in income['rows']];total=income['total'];note='Posted income less payroll reversals. Transfers and reimbursements are excluded.'
        elif metric=='spend':
            rows=[{'name':r[1],'detail':r[0]+' · '+r[2],'value':r[3]} for r in expenses]+[{'name':name+' reimbursement','detail':'Allocated to '+month,'value':-value} for name,value in credits];total=spent;note='Expenses already include reimbursements linked to specific payments. Category reimbursements are deducted separately below.'
        elif metric=='net':
            rows=[{'name':'Recorded income','value':income['total']},{'name':'Spending after reimbursements','value':-spent}];total=income['total']-spent;note='Recorded income minus recorded expenses; not a verified savings balance.'
        elif metric=='excluded':
            selected=c.execute("SELECT date,COALESCE(NULLIF(merchant,''),description),exclude_reason,amount FROM budget_transactions WHERE pending=0 AND excluded=1 AND exclude_reason NOT IN ('Reimbursement applied to expense','Incoming Venmo payment — review purpose','Category reimbursement') AND date LIKE ? AND (?='' OR account_id=?) ORDER BY date DESC",(month+'%',account,account)).fetchall()
            rows=[{'name':r[1],'detail':r[0]+' · '+r[2],'value':abs(r[3])} for r in selected];total=len(rows);unit='transactions';note='This headline is a count. The rows show each excluded amount, not a sum of losses.'
        else:
            guide=budget.report(c,month);total=guide['total'] if metric=='guide' else guide['progress']['target'] if metric=='budget' else guide['progress']['expected']
            factor=guide['progress']['elapsed']/guide['progress']['days'] if metric=='pace' else 1
            rows=[{'name':r['name'],'value':r['actual'] if metric=='guide' else r['target']*factor} for r in guide['rows']]
            note='All accounts, after reimbursements.' if metric=='guide' else ('Monthly targets × elapsed calendar days / days in month.' if metric=='pace' else 'Monthly take-home income × each category’s target percentage.')
    elif metric=='portfolio':
        title='Portfolio value';p=investment_data.report(c,currency);unit=currency;total=p['net'];by=defaultdict(float)
        for h in p['holdings']:by[h['account']]+=h['value']
        rows=[{'name':name,'value':value} for name,value in sorted(by.items(),key=lambda x:-x[1])]
        note='Signed holdings values, including brokerage cash reported as holdings. Separate bank balances and manual assets are excluded.'
    elif metric=='cash':
        title='Non-retirement cash';w=wealth.report(c);total=w['liquid']
        rows=[{'name':r['name'],'detail':(r.get('cash_source') or '')+' · '+(r.get('cash_as_of') or 'Date unavailable'),'value':r['cash']*(r['share']/100 if r['manual'] else 1)} for r in w['rows'] if r['cash'] is not None and r['bucket'] in ('cash','taxable') and (not r['manual'] or r['currency']=='USD') and r['cash']!=0]
        note='Non-retirement cash only. Missing cash is not treated as zero. Brokerage cash included in portfolio value is not additional money.'
    else:raise ValueError('Unknown metric')
    return dict(title=title,rows=rows,total=total,unit=unit,note=note)

@numbers.get('/number-details')
def detail():
    from dashboard import DB
    from ai_review import month_key
    from datetime import date
    try:month=month_key(request.args.get('month') or date.today().isoformat()[:7])
    except ValueError:abort(400)
    with sqlite3.connect(DB) as c:
        try:result=explanation(c,request.args.get('metric'),month,'USD',request.args.get('account',''))
        except ValueError:abort(400)
    return render_template('number_details.html',**result)
