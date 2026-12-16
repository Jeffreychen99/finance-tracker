import json,math,secrets,sqlite3,threading
from flask import Blueprint,render_template,request,session,abort,redirect,url_for,jsonify
import investment_data as data
import investment_news as news

investments=Blueprint('investments',__name__)
refresh_lock=threading.Lock()

ALLOCATION_COLORS = (
    '#79a9fc', '#f2c768', '#6cd5bc', '#e88f9c', '#b99bed', '#ef9d62',
    '#8bc983', '#8fcadf', '#d9bbdb', '#b8c6de', '#c8d97b', '#a5a9df',
)


def allocation_chart(entries):
    """Build the same shares for the chart and its accessible breakdown."""
    entries = list(entries)
    total = math.fsum(max(0, value) for _, value in entries)
    slices = []
    rows = []
    position = 0.0
    for index, (name, value) in enumerate(entries):
        color = ALLOCATION_COLORS[index % len(ALLOCATION_COLORS)] if value > 0 else None
        share = 100 * max(0, value) / total if total else 0
        rows.append({'name': name, 'value': value, 'color': color, 'share': share})
        if color:
            end = min(100, position + share)
            slices.append((color, position, end))
            position = end
    if slices:
        color, start, _ = slices[-1]
        slices[-1] = (color, start, 100)
    return {
        'rows': rows, 'total': total,
        'stops': ', '.join(f'{color} {start:.6f}% {end:.6f}%' for color, start, end in slices),
    }


def database():
    from dashboard import DB
    return DB

def check():
    if not session.get('csrf') or not secrets.compare_digest(request.form.get('csrf',''),session['csrf']):abort(403)

@investments.get('/')
def home():
    session.setdefault('csrf',secrets.token_urlsafe(32))
    import historical_prices
    with sqlite3.connect(database()) as c:
        from action_items import in_tab
        suggestions=in_tab(c,'investments')
        import stock_watch
        company_action=stock_watch.recommendation(c)
        if company_action:suggestions=[company_action,*suggestions]
        portfolio=data.report(c,'USD')
        import wealth as wealth_data
        wealth=wealth_data.report(c)
        import feedback,progress_tracker
        from datetime import date
        feedback_rows=feedback.history(c,'investments')
        progress=progress_tracker.report(c,date.today().strftime('%Y-%m'))
        import action_preferences,data_freshness,portfolio_insights,earnings_calendar
        suggestions,hidden_actions=action_preferences.apply(c,suggestions,'investments')
        freshness=data_freshness.portfolio(portfolio)
        dates=sorted({h['price_date'][:10] for h in portfolio['holdings'] if h['price_date']!='Not supplied'})
        price_dates=(' through '.join([dates[0],dates[-1]]) if dates else 'Not supplied')
        lookthrough=portfolio_insights.report(c,portfolio)
        calendar=earnings_calendar.report(c)
        overview=overview_context(c,portfolio)
        performance=overview['performance'];chart=overview['chart'];chart30=overview['chart30']
        account_breakdown=overview['account_breakdown'];account_scale=overview['account_scale']
        import ai_review as ai
        from datetime import date
        ai_review=ai.state(c,date.today().strftime('%Y-%m'))
        import llm_client
        web_news=llm_client.latest(c,'portfolio_web_news')
        from ai_tools import describe_news_assets
        describe_news_assets(web_news,portfolio)
        classification_review=llm_client.latest(c,'security_classification')
        c.execute('CREATE TABLE IF NOT EXISTS earnings_brief(id INTEGER PRIMARY KEY,result TEXT)')
        saved_earnings=c.execute('SELECT result FROM earnings_brief WHERE id=1').fetchone()
        earnings_brief=json.loads(saved_earnings[0]) if saved_earnings else None
        if earnings_brief:
            from datetime import timedelta
            earnings_brief['data']['events']=[e for e in earnings_brief['data']['events'] if date.today().isoformat()<=e['date']<=(date.today()+timedelta(days=30)).isoformat()]

        # News fetching is explicit and also initiated by the page once each day.
        c.execute('CREATE TABLE IF NOT EXISTS investment_news(source TEXT PRIMARY KEY,checked TEXT,data TEXT,error TEXT)')
        cached=[row for row in c.execute('SELECT source,checked,data,error FROM investment_news').fetchall() if row[0] in {feed[0] for feed in news.FEEDS}]
        headlines=sorted([x for _,_,raw,_ in cached for x in json.loads(raw)],key=lambda x:-x['stamp'])[:20]
    from datetime import datetime,timezone
    today=datetime.now(timezone.utc).date().isoformat()
    news_due=len(cached)<len(news.FEEDS) or any(row[1][:10]!=today for row in cached)
    import classification_jobs
    classification_jobs.start(database())
    import fund_allocations
    fund_allocations.start(database())
    historical_prices.start(database())
    classification_status=classification_jobs.state(database())
    scenario_data={'currency':portfolio['currency'],'net':portfolio['net'],'complex':portfolio['complex'],'count':len(portfolio['holdings']),'assets':{asset:sum(h['value'] for h in portfolio['holdings'] if h['label']['asset']==asset) for asset in data.ASSETS}}
    return render_template('investments.html',scenario_data=scenario_data,chart=chart,chart30=chart30,account_breakdown=account_breakdown,account_scale=account_scale,account_allocation=overview['account_allocation'],allocation_chart=allocation_chart,classification_status=classification_status,earnings_brief=earnings_brief,web_news=web_news,classification_review=classification_review,feedback_rows=feedback_rows,progress=progress,wealth=wealth,ai_review=ai_review,p=portfolio,performance=performance,suggestions=suggestions,hidden_actions=hidden_actions,action_tab="investments",freshness=freshness,price_dates=price_dates,lookthrough=lookthrough,calendar=calendar,csrf=session['csrf'],assets=data.ASSETS,regions=data.REGIONS,headlines=headlines,news_status=cached,news_due=news_due)

@investments.post('/refresh')
def refresh():
    check()
    if not refresh_lock.acquire(False):return 'Already refreshing',409
    try:
        data.sync(database())
        import historical_prices
        historical_prices.refresh(database(),force=True)
        import action_items
        action_items.sync(database())
        import investment_regions
        investment_regions.refresh(database())
        import portfolio_insights
        with sqlite3.connect(database()) as c:portfolio_insights.refresh(c,data.report(c))
    finally:refresh_lock.release()
    return '',204

@investments.post('/news')
def refresh_news():
    check()
    with sqlite3.connect(database()) as c:
        news.read(c,request.form.get('force')=='1')
        import stock_watch
        stock_watch.refresh(c,request.form.get('force')=='1')
        import earnings_calendar
        earnings_calendar.refresh(c,request.form.get('force')=='1')
    return '',204

@investments.post('/classification')
def classification():
    check();key=request.form.get('key','')
    label={k:request.form.get(k,'').strip() for k in ('asset','region','sector','industry')}
    if label['asset'] not in data.ASSETS or label['region'] not in data.REGIONS or any(not label[k] or len(label[k])>100 for k in ('sector','industry')):abort(400)
    try:
        for k in ('sp','china'):
            raw=request.form.get(k,'').strip();label[k]=float(raw) if raw else None
            if label[k] is not None and (not math.isfinite(label[k]) or not 0<=label[k]<=100):raise ValueError()
    except ValueError:abort(400)
    label['source']='Your saved estimate'
    with sqlite3.connect(database()) as c:
        from action_items import in_tab
        suggestions=in_tab(c,'investments')
        import stock_watch
        company_action=stock_watch.recommendation(c)
        if company_action:suggestions=[company_action,*suggestions]
        portfolio=data.report(c,request.form.get('currency','USD'))
        if key not in {h['key'] for h in portfolio['holdings']}:abort(400)
        if request.form.get('reset'):c.execute('DELETE FROM investment_labels WHERE security_key=?',(key,))
        else:c.execute('INSERT OR REPLACE INTO investment_labels VALUES(?,?)',(key,json.dumps(label)))
    return redirect(url_for('investments.home',currency=request.form.get('currency','USD')))

@investments.post('/research-refresh')
def research_refresh():
    check()
    import portfolio_insights,earnings_calendar
    with sqlite3.connect(database()) as c:
        portfolio_insights.refresh(c,data.report(c),True)
        earnings_calendar.refresh(c,True)
    return redirect(url_for('investments.home'))

@investments.post('/flow-treatment')
def flow_treatment():
    check();tid=request.form.get('id','')
    import investment_performance
    try:
        value=0 if request.form.get('operation')=='reset' else float(request.form.get('flow',''))
        if not math.isfinite(value):raise ValueError()
    except ValueError:abort(400)
    with sqlite3.connect(database()) as c:
        investment_performance.init(c)
        if not c.execute('SELECT 1 FROM investment_activity WHERE id=?',(tid,)).fetchone():abort(400)
        if request.form.get('operation')=='reset':c.execute('DELETE FROM investment_flow_overrides WHERE id=?',(tid,))
        else:c.execute('INSERT OR REPLACE INTO investment_flow_overrides VALUES(?,?)',(tid,value))
    return redirect(url_for('investments.home',_anchor='performance'))

def overview_context(c,portfolio):
    import wealth as wealth_data
    wealth=wealth_data.report(c)
    import investment_performance
    performance=investment_performance.report(c,portfolio['currency'])
    import portfolio_chart
    import historical_prices
    daily=historical_prices.daily_movement(c,portfolio)
    portfolio['movement']=daily or {'value':0,'covered':0,'dates':[],'movers':[]}
    reconstructed=historical_prices.reconstruct(c,portfolio)
    chart=portfolio_chart.build(reconstructed or performance)
    chart['reconstructed']=bool(reconstructed)
    chart['coverage']=reconstructed['coverage'] if reconstructed else 0
    reconstructed30=historical_prices.reconstruct(c,portfolio,days=30)
    chart30=portfolio_chart.build(reconstructed30 or performance,days=30)
    chart30.update(reconstructed=bool(reconstructed30),coverage=reconstructed30['coverage'] if reconstructed30 else 0)
    cash_by_id={r.get('account_id'):r for r in wealth['rows'] if not r['manual'] and r['currency']==portfolio['currency']}
    account_breakdown=[]
    for account in portfolio['accounts']:
        row=cash_by_id.pop(account['id'],{})
        cash=row.get('cash')
        move=(daily or {}).get('accounts',{}).get(account['id'])
        change_percent=100*move['value']/account['value'] if move and account['value']>0 else None
        coverage=100*move['covered']/abs(account['value']) if move and account['value'] else 0
        account_breakdown.append(dict(account,cash=cash,assets=max(0,account['value']-(cash or 0)),daily_percent=change_percent,daily_coverage=coverage))
    for aid,row in cash_by_id.items():
        if row['bucket']=='cash' and (row.get('cash') or 0)>0:
            account_breakdown.append({'id':aid,'name':row['name'],'nickname':row['nickname'],'value':row['cash'],'assets':0,'cash':row['cash'],'daily_percent':None,'daily_coverage':0})
    account_breakdown.sort(key=lambda a:-a['value'])
    account_scale=max([a['assets']+(a['cash'] or 0) for a in account_breakdown]+[1])
    return dict(p=portfolio,wealth=wealth,performance=performance,chart=chart,chart30=chart30,account_breakdown=account_breakdown,account_scale=account_scale,account_allocation=allocation_chart((a['name'],a['value']) for a in account_breakdown),csrf=session['csrf'])

@investments.get('/quotes/status')
def quote_status():
    import historical_prices
    return jsonify(historical_prices.status(database()))

@investments.post('/quotes/refresh')
def quote_refresh():
    check()
    import historical_prices
    historical_prices.start(database(),force=request.form.get('force')=='1')
    return jsonify(historical_prices.status(database())),202

@investments.get('/quotes/view')
def quote_view():
    session.setdefault('csrf',secrets.token_urlsafe(32))
    with sqlite3.connect(database()) as c:
        overview=overview_context(c,data.report(c,'USD'))
    return render_template('portfolio_quotes.html',**overview)

@investments.get('/holdings')
def holdings_page():
    session.setdefault('csrf',secrets.token_urlsafe(32))
    try:page=max(0,int(request.args.get('page','0')))
    except ValueError:abort(400)
    query=request.args.get('q','')[:200].casefold()
    with sqlite3.connect(database()) as c:portfolio=data.report(c,'USD')
    holdings=[h for h in portfolio['holdings'] if query in (h['ticker']+' '+h['name']+' '+h['account']).casefold()]
    total=len(holdings);pages=max(1,(total+9)//10);page=min(page,pages-1)
    html=render_template('holding_rows.html',holdings=holdings[page*10:page*10+10],p=portfolio,csrf=session['csrf'],assets=data.ASSETS,regions=data.REGIONS)
    return jsonify(html=html,page=page,pages=pages,total=total)
