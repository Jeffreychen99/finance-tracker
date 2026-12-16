"""User-owned account names, independent of provider labels."""
import json

def init(c):c.execute('CREATE TABLE IF NOT EXISTS account_nicknames(account_id TEXT PRIMARY KEY,nickname TEXT NOT NULL)')
def mapping(c):
    init(c);return dict(c.execute('SELECT account_id,nickname FROM account_nicknames'))
def accounts(c):
    from investment_data import account_display
    init(c);found={};names=mapping(c)
    if c.execute("SELECT 1 FROM sqlite_master WHERE name='transactions'").fetchone():
        for aid,name,item in c.execute('SELECT DISTINCT account_id,account_name,item_id FROM transactions'):
            if aid:found[aid]={'id':aid,'item':item,'name':name,'nickname':names.get(aid,'')}
    if c.execute("SELECT 1 FROM sqlite_master WHERE name='investment_snapshots'").fetchone():
        for item,provider,raw in c.execute('SELECT item_id,name,data FROM investment_snapshots WHERE data IS NOT NULL'):
            for a in json.loads(raw)['accounts']:
                found[a['account_id']]={'id':a['account_id'],'item':item,'name':account_display(provider,a),'nickname':names.get(a['account_id'],'')}
    return sorted(found.values(),key=lambda a:a['name'])
