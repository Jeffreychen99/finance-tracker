from datetime import datetime,timezone

def status(timestamp,error=''):
    if error:return 'Update failed — saved data'
    if not timestamp:return 'Not fetched'
    try:
        stamp=datetime.fromisoformat(timestamp.replace('Z','+00:00'))
        if stamp.tzinfo is None:stamp=stamp.replace(tzinfo=timezone.utc)
        hours=(datetime.now(timezone.utc)-stamp).total_seconds()/3600
    except ValueError:return 'Date unavailable'
    return 'Stale · over 48 hours' if hours>48 else 'Fetched recently'

def spending(c):
    rows=[]
    for item_id,fetched,error in c.execute('SELECT item_id,last_success,error FROM sync_state'):
        latest=c.execute('SELECT max(date),max(account_name) FROM transactions WHERE item_id=? AND pending=0',(item_id,)).fetchone()
        rows.append({'name':(latest[1] or 'Connection').split(' · ')[0],'fetched':fetched,'latest':latest[0],'status':status(fetched,error)})
    return rows

def portfolio(p):
    return [{'name':s['name'],'fetched':s['updated'],'status':status(s['updated'],s['error'])} for s in p['statuses']]
