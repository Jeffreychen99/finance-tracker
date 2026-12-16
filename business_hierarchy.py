"""Display-only parent groups; no new inferred security classifications."""
from collections import defaultdict

def build(rows,gaps,contributors=None):
 from investment_data import TECH_BUSINESSES
 short={'Software & IT services':'Software','Hardware & electronics':'Hardware','AI & data-center infrastructure':'AI infrastructure','Internet & digital platforms':'Internet platforms','AI applications':'AI apps','Broad technology':'Broad technology · funds','Healthcare':'Healthcare · broad','Consumer goods & services':'Consumer · broad','Industrials & transport':'Industrials & transport'}
 colors={'Technology':'#2563eb','Consumer':'#9333ea','Health':'#0891b2','Energy & utilities':'#b45309','Industry & materials':'#c2410c','Finance & property':'#4f46e5','Bonds':'#0f766e','Communications':'#be185d','Cash':'#15803d','Unmapped remainder':'#64748b','Other businesses':'#78716c'}
 contributors=contributors or {}
 def assets(category,ticker=None):
  return sorted((dict(row) for row in contributors.get(category,{}).values() if ticker is None or row['ticker']==ticker),key=lambda row:-row['value'])
 groups=defaultdict(list)
 for name,value in rows:
  if value<=0:continue
  if name in TECH_BUSINESSES:parent='Technology'
  elif name in ('Energy','Utilities'):parent='Energy & utilities'
  elif name in ('Industrials','Industrials & transport','Industrials & infrastructure','Materials'):parent='Industry & materials'
  elif name in ('Financial services','Finance','Real estate'):parent='Finance & property'
  elif name in ('Government bonds','Corporate bonds','Bonds'):parent='Bonds'
  elif name in ('Healthcare','Pharmaceuticals','Medical equipment','Healthcare services'):parent='Health'
  elif name in ('Consumer','Consumer goods & services','Consumer discretionary','Consumer staples'):parent='Consumer'
  elif name in ('Unknown','Unmapped remainder','Fund look-through unknown'):parent='Unmapped remainder'
  else:parent=name if name in colors else 'Other businesses'
  if name=='Unmapped remainder' and gaps:
   children=[{'name':x['ticker'],'value':x['value'],'reason':x.get('reason','Partial classification coverage'),'assets':assets(name,x['ticker'])} for x in gaps]
   remainder=value-sum(x['value'] for x in children)
   if remainder>1e-8:children.append({'name':'Other unresolved funds','value':remainder,'reason':'Partial classification coverage'})
   groups[parent].extend(children)
  else:groups[parent].append({'name':short.get(name,name),'value':value,'assets':assets(name),'reason':'Company classification unavailable' if name=='Unknown' else ''})
 result=[{'name':name,'value':sum(x['value'] for x in children),'color':colors.get(name,'#78716c'),'children':sorted(children,key=lambda x:-x['value'])} for name,children in groups.items()]
 return sorted(result,key=lambda x:(x['name']=='Cash',-x['value']))
