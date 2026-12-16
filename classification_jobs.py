"""Bounded daily classification research, off the page-rendering thread."""
import json,os,sqlite3,threading
from datetime import date,datetime,timezone
_lock=threading.Lock()
def init(c):c.execute('CREATE TABLE IF NOT EXISTS classification_job(id INTEGER PRIMARY KEY,day TEXT,status TEXT,error TEXT,applied INTEGER)')
def state(db):
    with sqlite3.connect(db) as c:
        init(c);r=c.execute('SELECT day,status,error,applied FROM classification_job WHERE id=1').fetchone()
    return dict(zip(('day','status','error','applied'),r)) if r else {'day':'','status':'idle','error':'','applied':0}
def start(db):
    if not os.getenv('OPENAI_API_KEY') or not _lock.acquire(False):return
    try:
        with sqlite3.connect(db) as c:
            init(c);r=c.execute('SELECT day,status FROM classification_job WHERE id=1').fetchone()
            if r and r[0]==date.today().isoformat() and r[1]!='running':_lock.release();return
            c.execute('INSERT OR REPLACE INTO classification_job VALUES(1,?,?,?,0)',(date.today().isoformat(),'running',''))
        threading.Thread(target=run,args=(db,),daemon=True).start()
    except Exception:_lock.release();raise

from performance_metrics import timed
@timed('classifications.refresh')
def run(db):
    applied=0;error='';seen=set()
    try:
        import ai_tools,investment_data
        for _ in range(3):
            result=ai_tools.research_classifications(db,seen)
            if not result:break
            with sqlite3.connect(db) as c:
                for suggestion in result['data']['classifications']:
                    if suggestion['url'] not in result.get('web_sources',{}):continue
                    for h in investment_data.report(c)['holdings']:
                        if h['ticker']!=suggestion['ticker']:continue
                        old=c.execute('SELECT data FROM investment_labels WHERE security_key=?',(h['key'],)).fetchone()
                        label=json.loads(old[0]) if old else {};changed=False
                        for dim in ('asset','region'):
                            if dim not in label and h['label'][dim]=='Unknown' and suggestion[dim]!='Unknown':label[dim]=suggestion[dim];changed=True
                        if changed:
                            label.update(source='AI-assisted issuer lookup · '+result['created'][:10],classification_source=suggestion['url'])
                            c.execute('INSERT OR REPLACE INTO investment_labels VALUES(?,?)',(h['key'],json.dumps(label)));applied+=1
    except Exception as e:error=str(e) if isinstance(e,RuntimeError) else 'Classification could not finish. Existing labels were preserved.'
    finally:
        with sqlite3.connect(db) as c:c.execute("UPDATE classification_job SET status='done',error=?,applied=? WHERE id=1",(error,applied))
        _lock.release()
