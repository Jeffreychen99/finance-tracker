import sqlite3,webbrowser,threading,secrets
from connect_plaid import connections
from plaid_store import items, institution_name
from pathlib import Path
from flask import Flask,render_template,request,session,redirect,url_for,abort,g
import json,math,re
import budget

ROOT=Path(__file__).resolve().parent
DB=ROOT/"state"/"finance.db"
refresh_lock=threading.Lock()
app=Flask(__name__)
import ui_runtime
ui_runtime.install(app,lambda:DB)
app.secret_key=secrets.token_hex(32)
app.register_blueprint(connections, url_prefix="/connections")
from investment_page import investments
app.register_blueprint(investments,url_prefix="/investments")
from stock_lookup import stocks
app.register_blueprint(stocks,url_prefix='/stocks')
from action_items import actions
app.register_blueprint(actions,url_prefix="/actions")
from ai_review import reviews
app.register_blueprint(reviews,url_prefix='/ai-review')
from ai_tools import helpers
app.register_blueprint(helpers,url_prefix='/ai-tools')
from planning import planning
app.register_blueprint(planning,url_prefix='/planning')
from feedback import feedback
app.register_blueprint(feedback,url_prefix='/feedback')
from category_rules import rules
app.register_blueprint(rules,url_prefix='/category-rules')
from local_backups import backups
app.register_blueprint(backups,url_prefix='/backups')
from number_details import numbers
app.register_blueprint(numbers)

@app.before_request
def start_timing():
    from time import perf_counter
    g.request_started=perf_counter()

@app.get('/diagnostics/performance')
def performance_diagnostics():
    from performance_metrics import snapshot
    return snapshot()

@app.before_request
def automatic_backup():
    if request.method=='GET' and request.path in ('/','/investments/','/connections/','/stocks/'):
        import local_backups
        local_backups.start(DB)


@app.before_request
def lightweight_shell():
    if request.method=='GET' and request.path in ('/','/investments/','/connections/','/stocks/') and request.headers.get('Sec-Fetch-Dest')=='document':
        return render_template('shell.html')

@app.after_request
def private_responses(response):
    if request.path in ('/','/investments/','/connections/','/stocks/'):
        from time import perf_counter
        from performance_metrics import record
        record('page:'+request.path,perf_counter()-g.request_started)
    if request.path.startswith('/static/'):
        response.cache_control.max_age=31536000 if request.args.get('v') else 0
    else:
        response.headers['Cache-Control']='no-store'
    return response

def short_account(name):
    name=name or ''
    mask=re.search(r'[•*](\d{2,4})',name)
    number=mask.group(1) if mask else ''
    low=name.lower()
    aliases=[('bank of america','BAML'),('baml','BAML'),('charles schwab','Schwab'),('schwab','Schwab'),('interactive brokers','IBKR'),('ibkr','IBKR'),('american express','Amex'),('amex','Amex'),('venmo','Venmo')]
    brand=next((v for k,v in aliases if k in low),name.split(' · ')[0])
    kind=next((v for k,v in [('credit','Credit Card'),('checking','Checking'),('savings','Savings'),('brokerage','Brokerage')] if k in low),'')
    return ' '.join(x for x in (brand,number,kind) if x)

app.jinja_env.filters['short_account']=short_account
app.jinja_env.globals['category_label']=lambda cat,sub,desc: next((name for name,pair in budget.CATEGORY_CHOICES.items() if tuple(pair)==(cat,sub)),budget.group(cat,sub,desc))


@app.get("/")
def home():
    from sync_local import init
    c=sqlite3.connect(DB)
    init(c)
    budget.init(c)
    from reimbursements import view
    view(c)
    c.commit()
    session.setdefault("csrf",secrets.token_urlsafe(32))
    accounts=c.execute("SELECT DISTINCT account_id,account_name FROM budget_transactions ORDER BY account_name").fetchall()
    account=request.args.get('account', '')
    statuses=[]
    for item in items():
        if item.get('products')==['investments']: continue
        row=c.execute('SELECT last_success,error FROM sync_state WHERE item_id=?',(item['item_id'],)).fetchone()
        statuses.append((institution_name(item),row[0] if row else None,row[1] if row else None))
    months=[r[0] for r in c.execute("SELECT DISTINCT substr(date,1,7) FROM budget_transactions WHERE pending=0 AND date<>'' ORDER BY 1 DESC")]
    month=request.args.get("month") or (months[0] if months else __import__("datetime").date.today().strftime("%Y-%m"))
    from ai_review import month_key
    try:month=month_key(month)
    except ValueError:abort(400)
    p=month+"%"

    spend=c.execute("""SELECT COALESCE(SUM(amount),0) FROM budget_transactions
      WHERE pending=0 AND excluded=0 AND amount>0 AND date LIKE ? AND (?='' OR account_id=?)""",(p,account,account)).fetchone()[0]

    import income_data
    income_report=income_data.report(c,month,account)
    income=income_report['total']

    from reimbursements import category_credits
    spend-=sum(value for _,value in category_credits(c,month,account))
    net=income-spend

    excluded_count=c.execute("""SELECT COUNT(*) FROM budget_transactions
      WHERE pending=0 AND excluded=1 AND exclude_reason NOT IN ('Reimbursement applied to expense','Incoming Venmo payment — review purpose','Category reimbursement') AND date LIKE ? AND (?='' OR account_id=?)""",(p,account,account)).fetchone()[0]

    income_sources=income_report['sources']

    largest_rows=c.execute("""SELECT date,merchant,description,account_name,category,amount
      FROM budget_transactions WHERE pending=0 AND excluded=0 AND amount>0 AND date LIKE ? AND (?='' OR account_id=?)
      ORDER BY amount DESC LIMIT 15""",(p,account,account)).fetchall()

    excluded=c.execute("""SELECT date,merchant,description,exclude_reason,amount
      FROM budget_transactions WHERE pending=0 AND excluded=1 AND exclude_reason NOT IN ('Reimbursement applied to expense','Incoming Venmo payment — review purpose','Category reimbursement') AND date LIKE ? AND (?='' OR account_id=?)
      ORDER BY date DESC""",(p,account,account)).fetchall()

    guide=budget.report(c,month)
    ledger=c.execute("SELECT t.transaction_id,t.date,t.merchant,t.description,t.amount,t.excluded,t.exclude_reason,'',t.account_name,t.category,t.subcategory FROM budget_transactions t WHERE t.date LIKE ? AND t.pending=0 AND t.amount>0 ORDER BY t.date DESC",(p,)).fetchall()
    from reimbursements import review
    payment_review=review(c,month,account)
    for payment in payment_review:
        notes=re.findall(r'"([^"\n]+)"',payment['note'] or '')
        payment['ai_note']=notes[-1][:300] if notes else ''
    from action_items import in_tab
    suggestions=in_tab(c,'spending')
    import action_preferences,data_freshness
    suggestions,hidden_actions=action_preferences.apply(c,suggestions,'spending')
    freshness=data_freshness.spending(c)
    import spending_patterns
    spending_trends=spending_patterns.trends(c,month)
    recurring=spending_patterns.recurring(c)
    import ai_review as ai
    ai_review=ai.state(c,month)
    import feedback,progress_tracker,category_rules as rules_data
    feedback_rows=feedback.history(c,'spending')
    progress=progress_tracker.report(c,month)
    category_rules=rules_data.report(c)
    rule_offer=rules_data.candidate(c,request.args.get('saved_category')) if request.args.get('saved_category') else None
    c.commit()
    c.close()
    return render_template('spending.html',feedback_rows=feedback_rows,progress=progress,category_rules=category_rules,rule_offer=rule_offer,income_report=income_report,ai_review=ai_review,spending_trends=spending_trends,recurring=recurring,suggestions=suggestions,hidden_actions=hidden_actions,action_tab="spending",freshness=freshness,payment_review=payment_review,category_choices=budget.CATEGORY_CHOICES,guide=guide,ledger=ledger,csrf=session["csrf"],accounts=accounts,account=account,statuses=statuses,months=months,month=month,income=income,spend=spend,net=net,
        excluded_count=excluded_count,income_sources=income_sources,
        largest_rows=largest_rows,excluded=excluded)

def check_form():
    if not session.get('csrf') or not secrets.compare_digest(request.form.get('csrf',''),session['csrf']): abort(403)

@app.post('/refresh')
def refresh_accounts():
    check_form()
    if not refresh_lock.acquire(blocking=False): return 'Refresh already running.',409
    try:
        from sync_local import main
        main(request_refresh=True)
        return '',204
    finally:
        refresh_lock.release()

@app.post('/reimbursements')
def link_reimbursement():
    check_form()
    from reimbursements import init,valid
    from plaid_store import locked
    receipt=request.form.get('receipt');expense=request.form.get('expense')
    with locked('sync.lock'),sqlite3.connect(DB) as c:
        init(c)
        if expense and expense.startswith('category:'):
            category=expense[len('category:'):];credit_month=request.form.get('credit_month','')
            from datetime import date
            try:date.fromisoformat(credit_month+'-01')
            except ValueError:abort(400)
            if category not in budget.DEFAULTS or not c.execute("SELECT 1 FROM transactions WHERE transaction_id=? AND amount<0 AND pending=0 AND lower(account_name) LIKE '%venmo%'",(receipt,)).fetchone():abort(400)
            c.execute('INSERT OR REPLACE INTO category_reimbursements VALUES(?,?,?)',(receipt,category,credit_month))
            c.execute('DELETE FROM reimbursements WHERE receipt_id=?',(receipt,))
            c.execute('DELETE FROM reimbursement_ignored WHERE receipt_id=?',(receipt,))
        elif expense:
            if not valid(c,receipt,expense):return 'Invalid reimbursement or repayments exceed the expense. Use Back to review.',400
            c.execute('DELETE FROM category_reimbursements WHERE receipt_id=?',(receipt,))
            c.execute('INSERT OR REPLACE INTO reimbursements VALUES(?,?)',(receipt,expense))
            c.execute('DELETE FROM reimbursement_ignored WHERE receipt_id=?',(receipt,))
        else:
            if not c.execute("SELECT 1 FROM transactions WHERE transaction_id=? AND amount<0 AND lower(account_name) LIKE '%venmo%'",(receipt,)).fetchone(): abort(400)
            c.execute('DELETE FROM category_reimbursements WHERE receipt_id=?',(receipt,))
            c.execute('DELETE FROM reimbursements WHERE receipt_id=?',(receipt,))
            c.execute('INSERT OR IGNORE INTO reimbursement_ignored VALUES(?)',(receipt,))
    return redirect(url_for('home',month=request.form.get('month',''),_anchor='payments-to-resolve'))

@app.post('/recurring-treatment')
def recurring_treatment():
    check_form()
    import spending_patterns
    key=request.form.get('key','');state=request.form.get('state','')
    if state not in ('confirmed','dismissed','candidate'):abort(400)
    with sqlite3.connect(DB) as c:
        if key not in {r['key'] for r in spending_patterns.recurring(c)['rows']}:abort(400)
        c.execute('INSERT OR REPLACE INTO recurring_labels VALUES(?,?)',(key,state))
    return redirect(url_for('home',month=request.form.get('month',''),_anchor='recurring'))

@app.post('/budget-settings')
def save_budget():
    check_form()
    try:
        cfg={'income':float(request.form['income']),'targets':{k:float(request.form[k]) for k in budget.DEFAULTS}}
        values=[cfg['income'],*cfg['targets'].values()]
        if any(not math.isfinite(v) or v<0 for v in values) or sum(cfg['targets'].values())>100: raise ValueError()
    except (ValueError,KeyError): return 'Enter nonnegative numbers and category percentages totaling at most 100%. Use Back to correct them.',400
    with sqlite3.connect(DB) as c:
        budget.init(c)
        c.execute('INSERT OR REPLACE INTO budget_settings VALUES(1,?)',(json.dumps(cfg),))
    return redirect(url_for('home',month=request.form.get('month','')))

@app.post('/transactions-edit')
def edit_transactions():
    check_form()
    from sync_local import reclassify_all
    from plaid_store import locked
    action=request.form.get('action');ids=request.form.getlist('ids')
    if action not in ('include','exclude','reset','category','category_reset') or not ids:
        return 'Select expenses and choose a category or treatment.',400
    if action=='category' and request.form.get('category') not in budget.CATEGORY_CHOICES: abort(400)
    with locked('sync.lock'), sqlite3.connect(DB) as c:
        budget.init(c)
        for tid in ids:
            if not c.execute('SELECT 1 FROM transactions WHERE transaction_id=?',(tid,)).fetchone(): abort(400)
            if action=='category': c.execute('INSERT OR REPLACE INTO category_labels VALUES(?,?,?)',(tid,*budget.CATEGORY_CHOICES[request.form['category']]))
            elif action=='category_reset': c.execute('DELETE FROM category_labels WHERE transaction_id=?',(tid,))
            elif action=='reset': c.execute('DELETE FROM transaction_overrides WHERE transaction_id=?',(tid,))
            else: c.execute('INSERT OR REPLACE INTO transaction_overrides VALUES(?,?)',(tid,int(action=='exclude')))
        reclassify_all(c)
    return redirect(url_for('home',month=request.form.get('month',''),saved_category=ids[0] if action=='category' and len(ids)==1 else None))

@app.get('/category-expenses')
def category_expenses():
    from ai_review import month_key
    try:month=month_key(request.args.get('month'))
    except ValueError:abort(400)
    category=request.args.get('category','')
    if category not in budget.DEFAULTS:abort(400)
    session.setdefault('csrf',secrets.token_urlsafe(32))
    from reimbursements import view
    with sqlite3.connect(DB) as c:
        view(c)
        candidates=c.execute("SELECT t.transaction_id,t.date,t.merchant,t.description,t.account_name,t.category,t.subcategory,t.amount,'',original.amount,t.account_id FROM budget_transactions t JOIN transactions original USING(transaction_id) WHERE t.date LIKE ? AND t.pending=0 AND t.excluded=0 AND t.amount>0 ORDER BY t.amount DESC,t.date DESC,t.transaction_id",(month+'%',)).fetchall()
    rows=[row for row in candidates if budget.group(row[5],row[6],row[3])==category]
    return render_template('category_expenses.html',rows=rows,csrf=session['csrf'],month=month,category_choices=budget.CATEGORY_CHOICES)

if __name__=="__main__":
    u="http://127.0.0.1:8766"
    threading.Timer(1,lambda:webbrowser.open(u)).start()
    print("Dashboard:",u)
    print("Press Ctrl+C to stop.")
    app.run(host="127.0.0.1",port=8766,debug=False)
