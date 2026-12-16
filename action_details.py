"""Route setup issues and calculate auditable, hypothetical portfolio reductions."""
import math

def partition(review):
    issues=list(review.get('accounts',[]));investments=[]
    for item in review.get('investments',[]):
        text=' '.join(str(item.get(k,'')) for k in ('title','assessment','action')).lower()
        if any(t in text for t in ('untracked','unconnected','employer equity','private equity','unknown look-through','unmapped','missing cash','missing data','classification gap','data coverage','consent required')):issues.append(item)
        else:investments.append(item)
    review['accounts']=issues;review['investments']=investments
    return review

def size_examples(review,facts):
    positions={p['ticker']:p for p in facts.get('position_sizing',[])};total=facts.get('portfolio',{}).get('net',0)
    for item in review.get('investments',[]):
        scenario=item.get('scenario') or {};position=positions.get(scenario.get('ticker',''))
        if not position or not total>0:continue
        try:target=float(scenario.get('target_percent',''))
        except (ValueError,TypeError):continue
        price=position['price'];quantity=position['quantity'];value=position['value']
        if not math.isfinite(target) or not 0<=target<=100 or not price>0 or not quantity>0:continue
        difference=value-total*target/100
        if difference<=0:continue
        item['sizing_example']={'ticker':position['ticker'],'shares':round(min(quantity,difference/price),2),'amount':round(difference,2),'target_percent':target,'price':round(price,2),'date':position['price_date'],'currency':facts['portfolio']['currency']}

NEWS_ACTION_INSTRUCTIONS = ''' AI outlook (impact) must be Strong buy, Weak buy, Hold, Weak sell or Strong sell. This is your evidence-based view over the next 1-3 months, not a sourced analyst rating. Strong requires compelling corroborated evidence; Weak means a modest directional case; Hold means no justified directional trade given the evidence. Explain the main reason/trigger in action. Never force a trade or a strong rating for variety. Distinguish a favorable outlook from permission to buy more when already concentrated.  For each affected asset, include trade_percent: a numeric string from 0 to 100 representing a proposed percentage reduction of the existing position, or an empty string when no trade is justified. Supply a reduction only when retrieved evidence and portfolio context support it; explain the rationale/trigger in action. Do not manufacture a trade to fill the column. For no trade, action must start "No trade suggested" and give a short reason or monitoring trigger. Never invent share counts, cash available, tax lots or an executable order. The app calculates illustrative shares locally; this is a proposed scenario, not an order submission.'''

def news_action_schema(llm):
    return llm.object_schema({**{k:llm.text_schema() for k in ('name','ticker','full_name','asset_type','action','street','rating_url','trade_percent')},'impact':{'type':'string','enum':['Strong buy','Weak buy','Hold','Weak sell','Strong sell']}})

def size_news_actions(result,portfolio):
    """Size evidence-backed reductions locally without sending quantities to the model."""
    positions={}
    for h in portfolio.get('holdings',[]):
        positions.setdefault(h.get('ticker'),[]).append(h)
    for point in result.get('data',{}).get('stories',[])+result.get('data',{}).get('events',[]):
        for asset in point.get('assets',[]):
            asset.pop('trade_example',None)
            holdings=positions.get(asset.get('ticker'),[])
            try:percent=float(asset.get('trade_percent',''))
            except (ValueError,TypeError):continue
            if not math.isfinite(percent) or not 0<percent<=100 or not holdings:continue
            if any(h.get('type') not in ('equity','etf','mutual fund') or not isinstance(h.get('quantity'),(int,float)) or not math.isfinite(h['quantity']) or h['quantity']<=0 or h.get('value',0)<=0 for h in holdings):continue
            shares=math.floor(sum(h['quantity'] for h in holdings)*percent)/100
            if shares<=0:continue
            asset['trade_example']='Sell {:g} shares of {} ({}% reduction scenario)'.format(shares,asset['ticker'],percent)
    return result
