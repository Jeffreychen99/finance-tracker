"""Evidence-based, read-only recommendations; no automatic financial actions."""
import json,sqlite3,math
from datetime import date,datetime,timezone,timedelta
from flask import Blueprint,render_template,request,session,redirect,url_for
from plaid_store import locked,items,institution_name
from connect_plaid import post
import budget,investment_data,reimbursements

actions=Blueprint('actions',__name__)

def init(c):
    c.execute('CREATE TABLE IF NOT EXISTS account_snapshots(item_id TEXT PRIMARY KEY,name TEXT,data TEXT,updated TEXT,error TEXT)')

def save_accounts(c,item,accounts):
    init(c)
    c.execute('INSERT INTO account_snapshots VALUES(?,?,?,?,?) ON CONFLICT(item_id) DO UPDATE SET name=excluded.name,data=excluded.data,updated=excluded.updated,error=excluded.error',(item['item_id'],institution_name(item),json.dumps(accounts),datetime.now(timezone.utc).isoformat(),''))

def sync(db):
    with locked('account-review.lock'),sqlite3.connect(db) as c:
        init(c);c.commit()
        for item in items():
            try:
                accounts=post('/accounts/get',{'access_token':item['access_token']})['accounts']
                with c:save_accounts(c,item,accounts)
            except Exception:
                with c:c.execute("INSERT INTO account_snapshots VALUES(?,?,'[]',NULL,?) ON CONFLICT(item_id) DO UPDATE SET error=excluded.error",(item['item_id'],institution_name(item),'Could not update balances; retry or reconnect.'))

def recommendations(c,today=None):
    today=today or date.today();month=today.isoformat()[:7]
    from sync_local import init as tx_init
    tx_init(c);budget.init(c);init(c);reimbursements.view(c)
    guide=budget.report(c,month,today)
    result=[]
    def add(key,priority,title,evidence,next_step,link):
        result.append({'key':key,'priority':priority,'title':title,'evidence':evidence,'next':next_step,'link':link})
    if not guide['income']:
        add('income',95,'Set a reliable monthly spending target','No usable paycheck baseline or manual income is configured.','Set monthly take-home income before judging spending against the budget.','/?month='+month+'#budget-settings')
    for row in guide['rows']:
        # Compare full limits first. Only variable everyday categories get pace alerts.
        target=row['target'];actual=row['actual'];everyday=actual
        if actual>target+max(50,target*.1) and target>=0 and guide['income']:
            add('spend-'+row['name'],80+min(10,(actual-target)/max(target,1)),f"Review {row['name']} spending",f"${actual:,.0f} spent versus a ${target:,.0f} monthly target.",'Reduce spending or revise an unrealistic target; open the category to inspect expenses.','/?month='+month+'#spending-guide')
        elif guide['income'] and today.day>=7 and row['name'] in ('Dining / drinks','Groceries','Personal / other') and everyday>target*today.day/guide['progress']['days']+max(75,target*.15):
            pace=target*today.day/guide['progress']['days']
            add('pace-'+row['name'],65,f"Slow the pace in {row['name']}",f"Spending is ${everyday:,.0f}; an even daily budget pace would be ${pace:,.0f}.",'Review recent purchases and decide how much of the remaining monthly budget to reserve.','/?month='+month+'#spending-guide')
    payments=reimbursements.review(c,month,include_options=False)
    pending=[r for r in payments if not r['linked'] and not r['ignored']]
    if pending:
        add('payments',92,'Resolve incoming Venmo payments',f"{len(pending)} payments totaling ${sum(r['amount'] for r in pending):,.2f} need a match or purpose.",'Assign reimbursements to a spending category/month or an original charge before judging spending.','/?month='+month+'#payments-to-resolve')
    assumed=c.execute("SELECT count(*) FROM budget_transactions WHERE date LIKE ? AND exclude_reason='Assumed internal transfer — review if external' AND amount>0",(month+'%',)).fetchone()[0]
    if assumed:add('transfers',88,'Check assumed outgoing transfers',f'{assumed} payments are currently excluded as internal transfers.','Confirm external payments such as taxes are counted as expenses.','/?month='+month+'#transaction-editor')
    snapshot_rows=c.execute('SELECT name,data,updated,error FROM account_snapshots').fetchall()
    if not snapshot_rows:add('balances',75,'Load account balances for cleanup suggestions','Account balance snapshots have not been fetched.','Click Refresh account checks here; an empty transaction history alone is not evidence that an account is unused.','/actions/')
    for name,raw,updated,error in snapshot_rows:
        if error or not updated or (today-date.fromisoformat(updated[:10])).days>7:
            add('stale-'+name,78,f'Refresh {name} account checks',error or 'The last successful balance check is more than seven days old.','Refresh balances before considering an account for cleanup.','/actions/');continue
        for account in json.loads(raw):
            balance=(account.get('balances') or {}).get('current')
            # Do not recommend closing retirement, brokerage, credit, or debt accounts.
            if account.get('type')!='depository' or not isinstance(balance,(float,int)) or not math.isfinite(balance) or abs(balance)>.01:continue
            aid=account['account_id'];oldest,newest=c.execute('SELECT min(date),max(date) FROM transactions WHERE account_id=? AND pending=0',(aid,)).fetchone()
            cutoff=(today-timedelta(days=180)).isoformat()
            if not oldest or oldest>cutoff or not newest or newest>cutoff:continue
            label=name+' · '+(account.get('name') or '')+' •'+(account.get('mask') or '')
            add('account-'+aid,55,'Review an apparently unused account',f'{label}: reported balance is zero; last observed transaction {newest}. Balance checked {updated[:10]}.','Consider closing only after checking fees, autopay, pending transfers and whether you still need it. The activity history may be incomplete.','/connections/')
    portfolio=investment_data.report(c)
    issues=[status for status in portfolio['statuses'] if status['error']]
    if issues:
        add('investment-access',94,'Enable or repair investment holdings', '; '.join(status['name']+': '+status['error'] for status in issues), 'Open Connected accounts → Enable investments for affected institutions, then refresh holdings.','/connections/')
    if not portfolio['holdings']:
        if not issues:add('holdings',85,'Complete your investment picture','No USD holdings are loaded; concentration cannot yet be measured.','Enable investment access for Schwab / IBKR and connect Fidelity, then refresh.','/investments/')
    else:
        gross=portfolio['gross'] or 1
        for dimension in ('sector','region'):
            unknown=sum(value for label,value in portfolio['exposures'][dimension] if 'unknown' in label.lower())
            if unknown/gross>.2:add('coverage-'+dimension,82,f'Improve {dimension} exposure coverage',f'{100*unknown/gross:.1f}% of USD gross holdings value is unclassified.','Review security estimates before deciding where to invest more. Fund look-through gaps can hide concentration.','/investments/#holdings')
        sector_rows=[(name,value) for name,value in portfolio['exposures']['sector'] if 'unknown' not in name.lower() and name!='Cash']
        for sector,value in sector_rows:
            if value/gross>.3:add('sector-'+sector,72,f'Review concentration in {sector}',f'{100*value/gross:.1f}% of USD gross holdings value is assigned to this sector; 30% is a review flag, not a recommended limit.','Consider directing future contributions toward broader sector exposure after checking overlap inside funds.','/investments/#exposures')
        china=portfolio['themes']['china']
        if china['value']/gross>.2:add('china',70,'Review China concentration',f"At least {100*china['value']/gross:.1f}% of USD gross holdings value is identified as China exposure; {100*china['unknown']/gross:.1f}% is unclassified.",'Compare country concentration with your long-term plan. The 20% review flag is illustrative, not an optimal allocation.','/investments/#exposures')
        add('balance',45,'Compare diversified allocation scenarios','You indicated that you can tolerate losses for a long period. That does not establish a target for each industry.','Explore the higher-equity example alongside the other mixes; check cash needs, fund overlap and geography before choosing.','/investments/#balance')
    result.sort(key=lambda r:(-r['priority'],r['key']))
    return result,snapshot_rows

def in_tab(c,tab):
    rows,_=recommendations(c)
    investment_keys=('investment-access','holdings','coverage-','sector-','china','balance')
    selected=[r for r in rows if (r['key'].startswith(investment_keys))==(tab=='investments') and r['key']!='balances' and not r['key'].startswith(('stale-','coverage-'))]
    if tab=='spending' and len(selected)<2:
        guide=budget.report(c,date.today().isoformat()[:7])
        if guide['income']:
            selected.append({'title':'Plan the remaining monthly budget','evidence':f"${guide['progress']['target']-guide['total']:,.0f} remains against your full-month spending target.",'next':'Reserve upcoming bills before deciding how much is available for optional spending.','link':'/?month='+date.today().isoformat()[:7]+'#spending-guide'})
        candidates=[r for r in guide['rows'] if r['actual']>0 and r['name'] in ('Dining / drinks','Personal / other','Groceries') and not any(item.get('key') in ('spend-'+r['name'],'pace-'+r['name']) for item in selected)]
        if candidates:
            row=candidates[0]
            selected.append({'title':'Review your largest flexible category','evidence':f"{row['name']}: ${row['actual']:,.0f} this month.",'next':'Open the category to check reimbursements and decide whether recent purchases fit your priorities.','link':'/?month='+date.today().isoformat()[:7]+'#spending-guide'})
    if tab=='spending':
        guide=budget.report(c,date.today().isoformat()[:7])
        for item in selected:
            for index,row in enumerate(guide['rows'],1):
                if item.get('key') in ('spend-'+row['name'],'pace-'+row['name']) or (item['title']=='Review your largest flexible category' and item['evidence'].startswith(row['name']+':')):
                    item['link']='/?month='+date.today().isoformat()[:7]+'#guide-detail-'+str(index)
    return selected

@actions.get('/')
def home():
    from dashboard import DB
    session.setdefault('csrf',__import__('secrets').token_urlsafe(32))
    with sqlite3.connect(DB) as c:rows,statuses=recommendations(c)
    return redirect('/');

@actions.post('/refresh')
def refresh():
    from dashboard import DB,check_form
    check_form();sync(DB)
    return redirect(url_for('actions.home'))

@actions.post('/preference')
def preference():
    from dashboard import DB,check_form
    from flask import abort
    import action_preferences
    check_form();tab=request.form.get('tab');operation=request.form.get('operation');key=request.form.get('key','')
    if tab not in ('spending','investments') or operation not in ('dismiss','snooze','restore'):abort(400)
    with sqlite3.connect(DB) as c:
        action_preferences.init(c)
        if operation=='restore':c.execute('DELETE FROM action_preferences WHERE key=? AND tab=?',(key,tab))
        else:
            candidates=in_tab(c,tab)
            if tab=='investments':
                import stock_watch
                extra=stock_watch.recommendation(c)
                if extra:candidates.insert(0,extra)
            item=next((r for r in candidates if action_preferences.identify(r,tab)==key),None)
            if not item:abort(400)
            until='dismissed' if operation=='dismiss' else (date.today()+timedelta(days=7)).isoformat()
            c.execute('INSERT OR REPLACE INTO action_preferences VALUES(?,?,?,?)',(key,item['title'],tab,until))
    return redirect('/investments/#recommendations' if tab=='investments' else '/#recommendations')
