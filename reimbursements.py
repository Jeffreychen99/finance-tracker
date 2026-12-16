"""Link incoming Venmo payments to expenses, preserving gross transaction data."""
import json,re
from datetime import date

def init(c):
    c.execute('CREATE TABLE IF NOT EXISTS income_treatments(transaction_id TEXT PRIMARY KEY,kind TEXT NOT NULL)')
    c.execute('CREATE TABLE IF NOT EXISTS category_reimbursements(receipt_id TEXT PRIMARY KEY,category TEXT NOT NULL,month TEXT NOT NULL)')
    c.execute('CREATE TABLE IF NOT EXISTS reimbursement_ignored(receipt_id TEXT PRIMARY KEY)')
    c.execute('CREATE TABLE IF NOT EXISTS reimbursements(receipt_id TEXT PRIMARY KEY, expense_id TEXT NOT NULL)')
    c.execute('CREATE INDEX IF NOT EXISTS reimbursement_expense ON reimbursements(expense_id)')
    c.execute('CREATE INDEX IF NOT EXISTS reimbursement_month ON category_reimbursements(month)')

def valid(c,receipt_id,expense_id):
    receipt=c.execute('SELECT amount,account_name,pending,raw_json FROM transactions WHERE transaction_id=?',(receipt_id,)).fetchone()
    expense=c.execute('SELECT amount,excluded,pending,raw_json FROM transactions WHERE transaction_id=?',(expense_id,)).fetchone()
    if not receipt or not expense or receipt[0]>=0 or 'venmo' not in (receipt[1] or '').lower() or receipt[2] or expense[0]<=0 or expense[1] or expense[2]:return False
    rc=json.loads(receipt[3] or '{}');ec=json.loads(expense[3] or '{}')
    if (rc.get('iso_currency_code'),rc.get('unofficial_currency_code')) != (ec.get('iso_currency_code'),ec.get('unofficial_currency_code')):return False
    used=c.execute('SELECT COALESCE(sum(-t.amount),0) FROM reimbursements r JOIN transactions t ON t.transaction_id=r.receipt_id WHERE r.expense_id=? AND r.receipt_id<>?',(expense_id,receipt_id)).fetchone()[0]
    return used-receipt[0]<=expense[0]+0.005

def auto_match(c):
    init(c)
    # Strong merchant-name matches only. Generic notes like "dinner" need review.
    expenses=c.execute('SELECT transaction_id,date,merchant,description,raw_json FROM transactions WHERE amount>0 AND excluded=0 AND pending=0').fetchall()
    for rid,rd,note,raw in c.execute("SELECT transaction_id,date,description,raw_json FROM transactions WHERE amount<0 AND pending=0 AND lower(account_name) LIKE '%venmo%' AND transaction_id NOT IN (SELECT receipt_id FROM reimbursements UNION SELECT receipt_id FROM reimbursement_ignored UNION SELECT receipt_id FROM category_reimbursements)").fetchall():
        rd=json.loads(raw or '{}').get('authorized_date') or rd
        candidates=[]
        for eid,ed,merchant,desc,eraw in expenses:
            name=(merchant or '').lower().strip()
            if len(name)<5 or name in ('venmo','paypal','safeway','whole foods','uber eats'):continue
            if not re.search(r'\b'+re.escape(name)+r'\b',(note or '').lower()):continue
            ed=json.loads(eraw or '{}').get('authorized_date') or ed
            try: gap=abs((date.fromisoformat(rd)-date.fromisoformat(ed)).days)
            except (ValueError,TypeError):continue
            if gap<=7 and valid(c,rid,eid):candidates.append(eid)
        if len(candidates)==1:c.execute('INSERT INTO reimbursements VALUES(?,?)',(rid,candidates[0]))

def view(c):
    # The temporary view reads current rows; recreate only once per connection.
    if c.execute("SELECT 1 FROM sqlite_temp_master WHERE name='budget_transactions'").fetchone():return
    import budget
    budget.init(c)
    init(c)
    import account_names
    account_names.init(c)
    import category_rules
    category_rules.init(c)
    # Ignore invalid/deleted/pending links; reductions stay in the expense's month.
    c.execute('DROP VIEW IF EXISTS temp.budget_transactions')
    cols=[r[1] for r in c.execute('PRAGMA table_info(transactions)')]
    expressions=[]
    for col in cols:
        if col=='amount': expressions.append('CASE WHEN t.amount>0 THEN max(0,t.amount-COALESCE((SELECT sum(-p.amount) FROM reimbursements r JOIN transactions p ON p.transaction_id=r.receipt_id WHERE r.expense_id=t.transaction_id AND p.amount<0 AND p.pending=0),0)) ELSE t.amount END AS amount')
        elif col=='excluded': expressions.append("CASE WHEN it.kind='wage_reversal' THEN 1 WHEN it.kind IN ('wages','other') THEN 0 WHEN it.kind='not_income' THEN 1 WHEN EXISTS(SELECT 1 FROM category_reimbursements cr WHERE cr.receipt_id=t.transaction_id) THEN 1 WHEN EXISTS(SELECT 1 FROM reimbursements r JOIN transactions e ON e.transaction_id=r.expense_id WHERE r.receipt_id=t.transaction_id AND e.amount>0 AND e.excluded=0 AND e.pending=0) THEN 1 ELSE t.excluded END AS excluded")
        elif col=='exclude_reason': expressions.append("CASE WHEN it.kind='wage_reversal' THEN 'Payroll reversal — offsets income' WHEN EXISTS(SELECT 1 FROM category_reimbursements cr WHERE cr.receipt_id=t.transaction_id) THEN 'Category reimbursement' WHEN EXISTS(SELECT 1 FROM reimbursements r JOIN transactions e ON e.transaction_id=r.expense_id WHERE r.receipt_id=t.transaction_id AND e.amount>0 AND e.excluded=0 AND e.pending=0) THEN 'Reimbursement applied to expense' WHEN t.amount<0 AND lower(t.account_name) LIKE '%venmo%' AND NOT EXISTS(SELECT 1 FROM reimbursement_ignored i WHERE i.receipt_id=t.transaction_id) THEN 'Incoming Venmo payment — review purpose' ELSE t.exclude_reason END AS exclude_reason")
        elif col=='account_name':expressions.append('COALESCE(n.nickname,t.account_name) AS account_name')
        elif col in ('category','subcategory'):
            wage='INCOME' if col=='category' else 'INCOME_WAGES';other='INCOME' if col=='category' else 'INCOME_OTHER_INCOME';transfer='TRANSFER_IN' if col=='category' else 'TRANSFER_IN_OTHER_TRANSFER_IN'
            expressions.append(f"CASE WHEN it.kind='wage_reversal' THEN '{'INCOME' if col=='category' else 'INCOME_WAGE_REVERSAL'}' WHEN it.kind='wages' THEN '{wage}' WHEN it.kind='other' THEN '{other}' WHEN it.kind='not_income' THEN '{transfer}' ELSE COALESCE(l.{col},cr.{col},m.{col},t.{col}) END AS {col}")
        else:expressions.append('t."'+col+'"')
    c.execute('CREATE TEMP VIEW budget_transactions AS SELECT '+','.join(expressions)+' FROM transactions t LEFT JOIN income_treatments it ON it.transaction_id=t.transaction_id LEFT JOIN account_nicknames n ON n.account_id=t.account_id LEFT JOIN category_labels l ON l.transaction_id=t.transaction_id LEFT JOIN category_rules cr ON cr.id=(SELECT r.id FROM category_rules r WHERE r.active=1 AND t.amount>0 AND r.account=t.account_id AND r.pattern=lower(trim(CASE WHEN r.field=\'merchant\' THEN t.merchant ELSE t.description END)) ORDER BY r.rowid DESC LIMIT 1) LEFT JOIN merchant_labels m ON t.amount>0 AND m.merchant=lower(trim(t.merchant))')

def review(c,month,account='',include_options=True):
    """Offer valid destinations; generic meal notes suggest dining, never auto-link."""
    view(c)
    result=[]
    expenses=c.execute("SELECT transaction_id,date,merchant,description,amount,category,raw_json FROM transactions WHERE amount>0 AND excluded=0 AND pending=0 ORDER BY date DESC").fetchall()
    prepared=[]
    used=dict(c.execute('SELECT r.expense_id,sum(-t.amount) FROM reimbursements r JOIN transactions t ON t.transaction_id=r.receipt_id GROUP BY r.expense_id')) if include_options else {}
    for eid,ed,merchant,description,gross,cat,raw in expenses if include_options else []:
        data=json.loads(raw or '{}')
        prepared.append((eid,ed,merchant,description,gross,cat,data.get('authorized_date') or ed,(data.get('iso_currency_code'),data.get('unofficial_currency_code'))))
    receipts=c.execute("SELECT t.transaction_id,t.date,t.description,t.amount,r.expense_id,i.receipt_id,t.raw_json FROM transactions t LEFT JOIN reimbursements r ON r.receipt_id=t.transaction_id LEFT JOIN reimbursement_ignored i ON i.receipt_id=t.transaction_id WHERE t.amount<0 AND t.pending=0 AND lower(t.account_name) LIKE '%venmo%' AND t.date LIKE ? AND (?='' OR t.account_id=?) ORDER BY t.date DESC",(month+'%',account,account)).fetchall()
    for rid,day,note,amount,linked,ignored,receipt_raw in receipts:
        receipt_data=json.loads(receipt_raw or '{}')
        currency=(receipt_data.get('iso_currency_code'),receipt_data.get('unofficial_currency_code'))
        category_credit=c.execute('SELECT category,month FROM category_reimbursements WHERE receipt_id=?',(rid,)).fetchone()
        applied_category=category_credit[0] if category_credit else None
        if linked:
            import budget
            target=c.execute('SELECT category,subcategory,description FROM budget_transactions WHERE transaction_id=?',(linked,)).fetchone()
            if target:applied_category=budget.group(*target)
        options=[]
        meal=bool(re.search(r'\b(brunch|breakfast|lunch|dinner|food|meal|drinks)\b',note or '',re.I))
        for eid,ed,merchant,description,gross,cat,authorized,expense_currency in prepared:
            already_used=used.get(eid,0)+(amount if linked==eid else 0)
            if currency!=expense_currency or already_used-amount>gross+0.005:continue
            try: gap=abs((date.fromisoformat(day)-date.fromisoformat(authorized)).days)
            except (ValueError,TypeError):gap=9999
            suggested=gap<=7 and ((meal and cat=='FOOD_AND_DRINK') or (merchant and len(merchant)>=5 and merchant.lower() in (note or '').lower()))
            options.append({'id':eid,'label':f'{ed} · {merchant or description} · ${gross:.2f}', 'suggested':suggested,'gap':gap})
        options.sort(key=lambda x:(not x['suggested'],x['gap'],x['id']))
        result.append({'id':rid,'date':day,'note':note,'amount':-amount,'applied_category':applied_category,'linked':linked,'category_credit':category_credit,'ignored':bool(ignored) or bool(category_credit),'options':options})
    return result

def category_credits(c,month,account=''):
    init(c)
    return c.execute("SELECT cr.category,sum(-t.amount) FROM category_reimbursements cr JOIN transactions t ON t.transaction_id=cr.receipt_id WHERE cr.month=? AND t.pending=0 AND t.amount<0 AND (?='' OR t.account_id=?) GROUP BY cr.category",(month,account,account)).fetchall()
