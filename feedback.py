"""Persistent recommendation feedback with reversible status and measured baseline."""
import hashlib,json,sqlite3
from datetime import date,datetime,timezone
from flask import Blueprint,request,abort,redirect
import budget
feedback=Blueprint('feedback',__name__)
METRICS=['Total spending',*budget.DEFAULTS,'Technology share %','Accessible cash']
def init(c):c.execute('CREATE TABLE IF NOT EXISTS recommendation_feedback(key TEXT PRIMARY KEY,tab TEXT,title TEXT,status TEXT,note TEXT,updated TEXT,metric TEXT,baseline REAL,baseline_month TEXT)')
def key(tab,title):return hashlib.sha256((tab+':'+title.strip().lower()).encode()).hexdigest()
def history(c,tab=None):
    init(c);rows=c.execute('SELECT key,tab,title,status,note,updated,metric,baseline,baseline_month FROM recommendation_feedback ORDER BY updated DESC').fetchall()
    return [dict(zip(('key','tab','title','status','note','updated','metric','baseline','baseline_month'),r)) for r in rows if not tab or r[1]==tab]
def context(c):
    return [{'topic':r['tab'],'recommendation':r['title'],'user_status':r['status'],'user_correction':r['note'],'date':r['updated'][:10]} for r in history(c) if r['status']!='active'][:20]
def apply(c,items,tab):
    hidden={r['key'] for r in history(c,tab) if r['status']!='active'}
    return [dict(i,feedback_key=key(tab,i['title'])) for i in items if key(tab,i['title']) not in hidden]
@feedback.post('/save')
def save():
    from dashboard import DB,check_form
    check_form();tab=request.form.get('tab');ident=request.form.get('key');status=request.form.get('status');note=request.form.get('note','').strip();month=request.form.get('month') or date.today().strftime('%Y-%m')
    if tab not in ('spending','investments') or status not in ('done','not_relevant','incorrect','active') or len(note)>500 or (status=='incorrect' and not note):abort(400)
    with sqlite3.connect(DB) as c:
        init(c);old=c.execute('SELECT title FROM recommendation_feedback WHERE key=? AND tab=?',(ident,tab)).fetchone()
        title=old[0] if old else None
        if title is None:
            from action_items import in_tab
            candidates=in_tab(c,tab)
            if c.execute("SELECT 1 FROM sqlite_master WHERE name='ai_reviews'").fetchone():
                for raw, in c.execute('SELECT data FROM ai_reviews WHERE data IS NOT NULL'):candidates+=json.loads(raw).get(tab,[])
            title=next((i['title'] for i in candidates if key(tab,i['title'])==ident),None)
        if title is None:abort(400)
        metric=request.form.get('metric') or ('Total spending' if tab=='spending' else 'Technology share %')
        if metric not in METRICS:abort(400)
        from progress_tracker import baseline,current_metric
        now_month=date.today().strftime('%Y-%m')
        value=current_metric(c,metric,now_month) if metric in ('Technology share %','Accessible cash') else baseline(c,metric,now_month)
        if status=='active':c.execute("UPDATE recommendation_feedback SET status='active' WHERE key=?",(ident,))
        else:c.execute('INSERT OR REPLACE INTO recommendation_feedback VALUES(?,?,?,?,?,?,?,?,?)',(ident,tab,title,status,note,datetime.now(timezone.utc).isoformat(),metric,value,now_month))
    target='/' if tab=='spending' else '/investments/'
    from urllib.parse import urlencode
    return redirect(target+'?'+urlencode({'month':month,'planning_updated':1})+'#recommendations')
