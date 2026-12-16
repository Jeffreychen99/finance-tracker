"""Seven-calendar-day chart from recorded snapshots; never backfill prices."""
from datetime import date,timedelta

def build(performance,today=None,days=7):
    today=today or date.today();start=today-timedelta(days=days-1)
    rows=[r for r in performance['rows'] if start.isoformat()<=r['day']<=today.isoformat()]
    adjusted=len(rows)>1 and all(r.get('percent') is not None and not r.get('reason') for r in rows[1:])
    factor=1;points=[]
    for i,row in enumerate(rows):
        if adjusted and i:factor*=1+row['percent']/100
        value=100*(factor-1) if adjusted else row['value']
        points.append({'date':row['day'],'value':value,'balance':row['value']})
    low=min((p['value'] for p in points),default=0);high=max((p['value'] for p in points),default=0)
    pad=(high-low)*.12 or max(abs(high)*.001,1);low-=pad;high+=pad
    for p in points:
        p['x']=65+440*(date.fromisoformat(p['date'])-start).days/(days-1)
        p['y']=175-140*(p['value']-low)/(high-low)
        p['label']='{:,.2f} {}'.format(p['balance'],performance['currency']) + (' · %+.2f%% return'%p['value'] if adjusted else '')
    return {'days':days,'points':points,'path':' '.join(('M' if i==0 else 'L')+str(p['x'])+','+str(p['y']) for i,p in enumerate(points)),'adjusted':adjusted,'start':start.isoformat(),'end':today.isoformat(),'low':low,'high':high,'currency':performance['currency']}
