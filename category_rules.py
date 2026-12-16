"""Previewable exact-match category rules; individual labels retain priority."""
import sqlite3,uuid
from flask import Blueprint,request,abort,render_template,redirect
rules=Blueprint('category_rules',__name__)
def init(c):c.execute('CREATE TABLE IF NOT EXISTS category_rules(id TEXT PRIMARY KEY,field TEXT,pattern TEXT,account TEXT,category TEXT,subcategory TEXT,active INTEGER)')
def candidate(c,tid):
    from budget import CATEGORY_CHOICES,init as budget_init
    budget_init(c);init(c)
    row=c.execute('SELECT merchant,description,account_id,category,subcategory FROM transactions WHERE transaction_id=? AND amount>0 AND pending=0',(tid,)).fetchone()
    if not row:return None
    label=c.execute('SELECT category,subcategory FROM category_labels WHERE transaction_id=?',(tid,)).fetchone() or row[3:5]
    category=next((name for name,pair in CATEGORY_CHOICES.items() if tuple(pair)==tuple(label)),None)
    if not category:return None
    field='merchant' if (row[0] or '').strip() else 'description';pattern=(row[0] if field=='merchant' else row[1]).strip().lower()
    if not pattern:return None
    return {'id':tid,'field':field,'pattern':pattern,'account':row[2],'category':category,'pair':label}
def matches(c,rule):
    # field is a server-selected allowlist; never interpolate user SQL.
    if rule['field'] not in ('merchant','description'):raise ValueError()
    return c.execute('SELECT t.transaction_id,t.date,COALESCE(NULLIF(t.merchant,\'\'),t.description),t.amount,l.category FROM transactions t LEFT JOIN category_labels l ON l.transaction_id=t.transaction_id WHERE t.amount>0 AND t.pending=0 AND lower(trim(t.'+rule['field']+'))=? AND t.account_id=? ORDER BY date DESC',(rule['pattern'],rule['account'])).fetchall()
@rules.get('/preview')
def preview():
    from dashboard import DB
    from flask import session
    with sqlite3.connect(DB) as c:
        rule=candidate(c,request.args.get('id'))
        if not rule:abort(400)
        rows=matches(c,rule)
    return render_template('rule_preview.html',rule=rule,rows=rows,csrf=session.get('csrf',''))
@rules.post('/save')
def save():
    from dashboard import DB,check_form
    check_form();tid=request.form.get('id')
    with sqlite3.connect(DB) as c:
        rule=candidate(c,tid)
        if not rule:abort(400)
        # Require the previewed category and pattern to remain current.
        if request.form.get('pattern')!=rule['pattern'] or request.form.get('category')!=rule['category']:return 'The transaction changed. Open a fresh preview.',409
        existing=c.execute('SELECT id FROM category_rules WHERE field=? AND pattern=? AND account=?',(rule['field'],rule['pattern'],rule['account'])).fetchone()
        c.execute('INSERT OR REPLACE INTO category_rules VALUES(?,?,?,?,?,?,1)',(existing[0] if existing else str(uuid.uuid4()),rule['field'],rule['pattern'],rule['account'],*rule['pair']))
    return redirect('/?planning_updated=1#category-rules')
@rules.post('/toggle')
def toggle():
    from dashboard import DB,check_form
    check_form();active=request.form.get('active')
    if active not in ('0','1'):abort(400)
    with sqlite3.connect(DB) as c:
        init(c)
        if not c.execute('SELECT 1 FROM category_rules WHERE id=?',(request.form.get('id'),)).fetchone():abort(400)
        c.execute('UPDATE category_rules SET active=? WHERE id=?',(int(active),request.form['id']))
    return redirect('/?planning_updated=1#category-rules')
def report(c):
    init(c)
    return [dict(zip(('id','field','pattern','account','category','subcategory','active'),r)) for r in c.execute('SELECT * FROM category_rules ORDER BY pattern')]
