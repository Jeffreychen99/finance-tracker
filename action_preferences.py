"""Local, reversible dismissal and snoozing of recommendations."""
import hashlib
from datetime import date,timedelta

def init(c):
    c.execute('CREATE TABLE IF NOT EXISTS action_preferences(key TEXT PRIMARY KEY,title TEXT,tab TEXT,until_date TEXT)')

def identify(item,tab):
    identity=item.get('key') or item['title']
    if 'company news' in item['title'].lower():identity+=':'+item['link']
    if tab=='spending':identity+=':'+date.today().strftime('%Y-%m')
    return hashlib.sha256((tab+':'+identity).encode()).hexdigest()

def apply(c,items,tab):
    init(c);hidden={key:until for key,until in c.execute('SELECT key,until_date FROM action_preferences WHERE tab=?',(tab,))}
    import feedback
    items=feedback.apply(c,items,tab)
    visible=[]
    for item in items:
        item=dict(item,key=identify(item,tab))
        until=hidden.get(item['key'])
        if until and (until=='dismissed' or until>date.today().isoformat()):continue
        visible.append(item)
    saved=[{'key':key,'title':title,'until':until} for key,title,until in c.execute('SELECT key,title,until_date FROM action_preferences WHERE tab=?',(tab,)) if until=='dismissed' or until>date.today().isoformat()]
    return visible[:3],saved
