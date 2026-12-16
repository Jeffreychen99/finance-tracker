"""Posted spending trends and reviewable recurring-charge candidates."""
import calendar,hashlib,re
from collections import defaultdict
from datetime import date,timedelta
from statistics import median
import budget

def init(c):c.execute('CREATE TABLE IF NOT EXISTS recurring_labels(key TEXT PRIMARY KEY,state TEXT NOT NULL)')
def trends(c,month):
    try:end=date.fromisoformat(month+'-01')
    except ValueError:end=date.today().replace(day=1)
    months=[]
    for _ in range(6):
        key=end.strftime('%Y-%m');report=budget.report(c,key)
        months.append({'month':key,'total':report['total'],'categories':{r['name']:r['actual'] for r in report['rows']},'partial':key==date.today().strftime('%Y-%m'),'count':c.execute('SELECT count(*) FROM transactions WHERE date LIKE ? AND pending=0',(key+'%',)).fetchone()[0]})
        end=(end-timedelta(days=1)).replace(day=1)
    months.reverse();scale=max([m['total'] for m in months]+[1])
    for month in months:month['width']=max(0,100*month['total']/scale)
    return months

def recurring(c,today=None):
    today=today or date.today();init(c);labels=dict(c.execute('SELECT key,state FROM recurring_labels'));groups=defaultdict(list)
    rows=c.execute("SELECT account_id,account_name,merchant,description,date,amount FROM transactions WHERE pending=0 AND excluded=0 AND amount>0 AND date>=?",((today-timedelta(days=400)).isoformat(),))
    for aid,account,merchant,description,day,amount in rows:
        name=(merchant or description or '').strip()
        if not name:continue
        normalized=' '.join(name.lower().split())
        key=hashlib.sha256((str(aid)+':'+normalized).encode()).hexdigest()
        groups[key].append((date.fromisoformat(day),amount,name,account))
    found=[]
    for key,rows in groups.items():
        rows.sort();days=sorted(set(r[0] for r in rows))
        if len(days)<3:continue
        gaps=[(b-a).days for a,b in zip(days,days[1:])];gap=median(gaps)
        period=next((p for p,tolerance in [(7,2),(14,3),(30,6),(90,12)] if abs(gap-p)<=tolerance),None)
        if not period or sum(abs(g-period)<=max(2,period*.2) for g in gaps)/len(gaps)<.8:continue
        amounts=[r[1] for r in rows];amount=median(amounts)
        if max(abs(x-amount) for x in amounts)>max(5,amount*.25):continue
        if (today-days[-1]).days>period*2:continue
        next_day=days[-1]+timedelta(days=period)
        found.append({'key':key,'name':rows[-1][2],'account':rows[-1][3],'amount':amount,'period':{7:'Weekly',14:'Every two weeks',30:'Monthly',90:'Quarterly'}[period],'monthly':amount*{7:52/12,14:26/12,30:1,90:1/3}[period],'next':next_day.isoformat(),'last':days[-1].isoformat(),'count':len(rows),'state':labels.get(key,'candidate')})
    found.sort(key=lambda row:-row['monthly'])
    return {'rows':found,'monthly':sum(r['monthly'] for r in found if r['state']=='confirmed')}
