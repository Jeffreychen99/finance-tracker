"""Private local preference backups; credentials and transaction history are excluded."""
import json,os,re,sqlite3,threading
from datetime import datetime,timezone
from pathlib import Path
from flask import Blueprint,request,redirect,send_file,abort
backups=Blueprint('backups',__name__)
TABLES=('budget_settings','transaction_overrides','reimbursement_ignored','reimbursements','category_labels','merchant_labels','investment_labels','category_reimbursements','investment_flow_overrides','account_nicknames','recurring_labels','ai_review_profile','wealth_settings','manual_wealth','cash_reserves','income_treatments','category_rules','recommendation_feedback','action_preferences')
_lock=threading.RLock()
_attempted={}

def directory(db):return Path(db).parent/'backups'
def snapshot(db):
    tables={}
    with sqlite3.connect(db,timeout=15) as c:
        c.execute('BEGIN')
        available={r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        for name in TABLES:
            if name not in available:continue
            columns=[r[1] for r in c.execute('PRAGMA table_info("'+name+'")')]
            tables[name]={'columns':columns,'rows':c.execute('SELECT * FROM "'+name+'"').fetchall()}
    return {'version':1,'created':datetime.now(timezone.utc).isoformat(),'tables':tables}
def create(db,reason='manual'):
    with _lock:
        folder=directory(db);folder.mkdir(parents=True,exist_ok=True);folder.chmod(0o700)
        payload=snapshot(db);payload['reason']=reason
        name=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%f')+'-'+reason+'.json';path=folder/name
        fd=os.open(str(path),os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
        with os.fdopen(fd,'w') as f:json.dump(payload,f,allow_nan=False);f.flush();os.fsync(f.fileno())
        # Retain 14 daily snapshots; manual and pre-restore backups remain until user removal.
        daily=sorted(folder.glob('*-daily.json'),reverse=True)
        for old in daily[14:]:old.unlink()
        return path

def listing(db):
    return [{'name':p.name,'created':datetime.fromtimestamp(p.stat().st_mtime,timezone.utc).strftime('%Y-%m-%d %H:%M UTC'),'size':p.stat().st_size} for p in sorted(directory(db).glob('*.json'),reverse=True)[:20]]
def resolve(db,name):
    if not re.fullmatch(r'\d{8}T\d{12}-(manual|daily|before-restore)\.json',name or ''):raise ValueError('Invalid backup')
    path=directory(db)/name
    if not path.is_file() or path.is_symlink():raise ValueError('Backup not found')
    return path

def restore(db,name):
    from plaid_store import locked
    with _lock,locked('sync.lock'):
        path=resolve(db,name)
        if path.stat().st_size>20_000_000:raise ValueError('Backup is too large')
        data=json.loads(path.read_text())
        if data.get('version')!=1 or not isinstance(data.get('tables'),dict) or not set(data['tables'])<=set(TABLES):raise ValueError('Unsupported backup')
        with sqlite3.connect(db,timeout=15) as c:
            for table,content in data['tables'].items():
                columns=[r[1] for r in c.execute('PRAGMA table_info("'+table+'")')]
                if not columns or content.get('columns')!=columns:raise ValueError('Backup schema does not match this app')
                rows=content.get('rows')
                if not isinstance(rows,list) or len(rows)>100000 or any(not isinstance(row,list) or len(row)!=len(columns) or any(isinstance(v,(dict,list)) for v in row) for row in rows):raise ValueError('Invalid backup rows')
            create(db,'before-restore')
            c.execute('BEGIN IMMEDIATE')
            for table,content in data['tables'].items():
                c.execute('DELETE FROM "'+table+'"')
                placeholders=','.join('?' for _ in content['columns'])
                c.executemany('INSERT INTO "'+table+'" VALUES('+placeholders+')',content['rows'])
            from sync_local import reclassify_all
            reclassify_all(c)

def daily(db):
    key=str(db);today=datetime.now(timezone.utc).strftime('%Y%m%d')
    with _lock:
        if _attempted.get(key)==today:return
        if not Path(db).exists():return
        if any(directory(db).glob(today+'*-daily.json')):_attempted[key]=today;return
        create(db,'daily');_attempted[key]=today

def start(db):
    if _attempted.get(str(db))==datetime.now(timezone.utc).strftime('%Y%m%d'):return
    def run():
        try:daily(db)
        except (OSError,sqlite3.Error,ValueError):pass # Manual creation reports actionable failures.
    threading.Thread(target=run,daemon=True).start()

@backups.post('/create')
def create_route():
    from dashboard import DB,check_form
    check_form();create(DB)
    return redirect('/connections/?planning_updated=1#backups')
@backups.get('/download/<name>')
def download(name):
    from dashboard import DB
    try:path=resolve(DB,name)
    except ValueError:abort(404)
    return send_file(path,as_attachment=True,download_name=path.name)
@backups.post('/restore')
def restore_route():
    from dashboard import DB,check_form
    check_form()
    if request.form.get('confirm')!='restore':abort(400)
    try:restore(DB,request.form.get('name'))
    except (ValueError,sqlite3.Error):return 'Backup could not be restored. Current settings were preserved.',400
    return redirect('/connections/?planning_updated=1#backups')
