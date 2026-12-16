"""Local edits for wealth, reserves and income reconciliation."""
import math,sqlite3,uuid,threading
from datetime import date
from flask import Blueprint,request,abort,redirect,jsonify
import wealth
planning=Blueprint('planning',__name__);lock=threading.Lock()
def db():
    from dashboard import DB
    return DB
def check():
    from dashboard import check_form
    check_form()
def number(name,default=None):
    try:value=float(request.form.get(name,default))
    except (ValueError,TypeError):abort(400)
    if not math.isfinite(value) or value<0:abort(400)
    return value
def text(name):
    value=request.form.get(name,'').strip()
    if not value or len(value)>100:abort(400)
    return value
def day(name,optional=False):
    value=request.form.get(name,'')
    if optional and not value:return ''
    try:date.fromisoformat(value)
    except ValueError:abort(400)
    if len(value)!=10 or (name=='as_of' and date.fromisoformat(value)>date.today()):abort(400)
    return value
@planning.post('/manual')
def manual():
    check();ident=request.form.get('id') or str(uuid.uuid4());operation=request.form.get('operation','save')
    with sqlite3.connect(db()) as c:
        wealth.init(c)
        if request.form.get('id') and not c.execute('SELECT 1 FROM manual_wealth WHERE id=?',(ident,)).fetchone():abort(400)
        if operation in ('archive','restore'):c.execute('UPDATE manual_wealth SET active=? WHERE id=?',(int(operation=='restore'),ident))
        elif operation=='save':
            kind=request.form.get('kind');cur=request.form.get('currency','USD');share=number('share',100)
            if kind not in ('cash','taxable','retirement','illiquid','debt') or cur not in ('USD','CAD','EUR','GBP','HKD','CNY') or share>100:abort(400)
            c.execute('INSERT OR REPLACE INTO manual_wealth VALUES(?,?,?,?,?,?,?,1)',(ident,text('name'),kind,number('value'),cur,day('as_of'),share))
        else:abort(400)
    return redirect('/connections/?planning_updated=1#wealth')
@planning.post('/reserve')
def reserve():
    check();ident=request.form.get('id') or str(uuid.uuid4())
    with sqlite3.connect(db()) as c:
        wealth.init(c)
        if request.form.get('id') and not c.execute('SELECT 1 FROM cash_reserves WHERE id=?',(ident,)).fetchone():abort(400)
        if request.form.get('operation')=='archive':c.execute('UPDATE cash_reserves SET active=0 WHERE id=?',(ident,))
        else:
            kind=request.form.get('kind');target=number('target');allocated=number('allocated')
            if kind not in ('emergency','tax','travel','purchase','other'):abort(400)
            total=c.execute('SELECT COALESCE(sum(allocated),0) FROM cash_reserves WHERE active=1 AND id<>?',(ident,)).fetchone()[0]
            if total+allocated>wealth.report(c)['liquid']+.005:return 'Allocated reserves exceed identified cash. Reduce allocations or add missing cash balances first.',400
            c.execute('INSERT OR REPLACE INTO cash_reserves VALUES(?,?,?,?,?,?,1)',(ident,text('name'),kind,target,allocated,day('due',True)))
    return redirect('/connections/?planning_updated=1#wealth')
@planning.post('/balances-refresh')
def balances_refresh():
    check()
    if not lock.acquire(False):return 'Refresh already running.',409
    try:
        import action_items
        action_items.sync(db())
        return '',204
    finally:lock.release()

@planning.post('/income')
def income():
    check();tid=request.form.get('id');kind=request.form.get('kind')
    if kind not in ('wages','other','not_income','reset'):abort(400)
    with sqlite3.connect(db()) as c:
        import reimbursements
        reimbursements.init(c)
        if not c.execute("SELECT 1 FROM transactions WHERE transaction_id=? AND amount<0 AND pending=0 AND lower(account_name) NOT LIKE '%venmo%'",(tid,)).fetchone():abort(400)
        if kind=='reset':c.execute('DELETE FROM income_treatments WHERE transaction_id=?',(tid,))
        else:c.execute('INSERT OR REPLACE INTO income_treatments VALUES(?,?)',(tid,kind))
    from flask import url_for
    return redirect(url_for('home',month=request.form.get('month'),_anchor='income-reconciliation'))
