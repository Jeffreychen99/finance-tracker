import os,json,sqlite3,requests
from pathlib import Path
from dotenv import load_dotenv
from plaid_store import items, institution_name, locked

ROOT=Path(__file__).resolve().parent
STATE=ROOT/"state"; STATE.mkdir(exist_ok=True)
DB=STATE/"finance.db"; RULES_FILE=ROOT/"rules.json"

load_dotenv(ROOT/".env")
load_dotenv(Path.home()/".env")
CID=os.environ["PLAID_CLIENT_ID"]; SECRET=os.environ["PLAID_SECRET"]
ENV=os.getenv("PLAID_ENV","production")
BASE={"sandbox":"https://sandbox.plaid.com","development":"https://development.plaid.com","production":"https://production.plaid.com"}[ENV]

def post(path,payload):
    r=requests.post(BASE+path,json={"client_id":CID,"secret":SECRET,**payload},timeout=90)
    if not r.ok: raise RuntimeError(f"{path}: {r.status_code} {r.json().get('error_code', 'REQUEST_FAILED')}")
    return r.json()

def readj(p,d=None): return json.loads(p.read_text()) if p.exists() else d
def writej(p,d):
    p.write_text(json.dumps(d,indent=2))
    os.chmod(p,0o600)

def load_rules():
    return readj(RULES_FILE, {"exclude_contains":[],"exclude_exact":[]}) or {}

def classify_exclusion(merchant, description, category="", subcategory=""):
    from budget import tax_payment
    if tax_payment(category, subcategory, description):
        return 0, ""
    rules=load_rules()
    m=(merchant or "").lower(); d=(description or "").lower()
    haystack=f"{m} {d}"
    for rule in rules.get("exclude_exact",[]):
        pat=(rule.get("pattern") or "").lower()
        if m==pat or d==pat:
            return 1, rule.get("reason") or "Excluded by rule"
    for rule in rules.get("exclude_contains",[]):
        pat=(rule.get("pattern") or "").lower()
        if pat and pat in haystack:
            return 1, rule.get("reason") or "Excluded by rule"
    # Restrict these rules to investment transfers, not brokerage fees or purchases.
    if subcategory in {"TRANSFER_OUT_INVESTMENT_AND_RETIREMENT_FUNDS", "TRANSFER_IN_INVESTMENT_AND_RETIREMENT_FUNDS"} and category in {"TRANSFER_IN", "TRANSFER_OUT"}:
        for rule in rules.get("own_brokerage_transfers", []):
            if any(alias.lower() in haystack for alias in rule.get("aliases", []) if alias):
                return 1, "Transfer between own accounts: " + rule["name"]
    if category in {"TRANSFER_IN", "TRANSFER_OUT"} and subcategory != "TRANSFER_OUT_WITHDRAWAL":
        return 1, "Assumed internal transfer — review if external"
    if subcategory == "LOAN_PAYMENTS_CREDIT_CARD_PAYMENT":
        return 1, "Credit card payment / transfer"
    return 0, ""

def ensure_column(conn,name,ddl):
    cols={r[1] for r in conn.execute("PRAGMA table_info(transactions)")}
    if name not in cols:
        conn.execute(f"ALTER TABLE transactions ADD COLUMN {name} {ddl}")

def init(c):
    c.executescript("""
    CREATE TABLE IF NOT EXISTS transactions(
      transaction_id TEXT PRIMARY KEY, account_id TEXT, account_name TEXT, date TEXT,
      merchant TEXT, description TEXT, amount REAL, payment_channel TEXT,
      category TEXT, subcategory TEXT, pending INTEGER, raw_json TEXT
    );
    CREATE INDEX IF NOT EXISTS idx_date ON transactions(date);
    """)
    c.execute("CREATE TABLE IF NOT EXISTS sync_state(item_id TEXT PRIMARY KEY, cursor TEXT, last_success TEXT, error TEXT)")
    ensure_column(c,"item_id","TEXT")
    ensure_column(c,"excluded","INTEGER DEFAULT 0")
    ensure_column(c,"exclude_reason","TEXT DEFAULT ''")

def upsert(c,tx,accounts):
    p=tx.get("personal_finance_category") or {}
    merchant=tx.get("merchant_name") or ""
    desc=tx.get("name") or ""
    excluded,reason=classify_exclusion(merchant,desc,p.get("primary"),p.get("detailed"))
    c.execute("""
    INSERT INTO transactions(
      transaction_id,account_id,account_name,date,merchant,description,amount,
      payment_channel,category,subcategory,pending,raw_json,excluded,exclude_reason
    ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)
    ON CONFLICT(transaction_id) DO UPDATE SET
      account_id=excluded.account_id,account_name=excluded.account_name,date=excluded.date,
      merchant=excluded.merchant,description=excluded.description,amount=excluded.amount,
      payment_channel=excluded.payment_channel,category=excluded.category,
      subcategory=excluded.subcategory,pending=excluded.pending,raw_json=excluded.raw_json,
      excluded=excluded.excluded,exclude_reason=excluded.exclude_reason
    """,(
      tx.get("transaction_id"),tx.get("account_id"),accounts.get(tx.get("account_id"),""),
      tx.get("date") or "",merchant,desc,float(tx.get("amount") or 0),
      tx.get("payment_channel") or "",p.get("primary") or "",p.get("detailed") or "",
      1 if tx.get("pending") else 0,json.dumps(tx),excluded,reason
    ))

def reclassify_all(c):
    from budget import init as budget_init
    budget_init(c)
    overrides=dict(c.execute("SELECT transaction_id,excluded FROM transaction_overrides"))
    for tid,m,d,cat,sub in c.execute("SELECT transaction_id,merchant,description,category,subcategory FROM transactions").fetchall():
        ex,reason=classify_exclusion(m,d,cat,sub)
        if tid in overrides:
            ex=overrides[tid];reason="Manually excluded" if ex else "Manually included expense"
        c.execute("UPDATE transactions SET excluded=?,exclude_reason=? WHERE transaction_id=?",(ex,reason,tid))

    from reimbursements import auto_match
    auto_match(c)

def sync_item(c, item):
    token = item['access_token']
    item_id = item['item_id']
    name = institution_name(item)
    account_rows=post('/accounts/get', {'access_token':token}).get('accounts', [])
    from action_items import save_accounts
    with c: save_accounts(c,item,account_rows)
    accounts = {a['account_id']: f"{name} · {a.get('name', '')} •{a.get('mask') or ''}"
                for a in account_rows}
    row = c.execute('SELECT cursor FROM sync_state WHERE item_id=? AND last_success IS NOT NULL', (item_id,)).fetchone()
    cursor = row[0] if row else None
    if row is None:
        legacy = readj(STATE/'plaid_item.json')
        if legacy and legacy['item_id'] == item_id:
            cursor = (readj(STATE/'cursor.json', {}) or {}).get('cursor')
    start = cursor
    added, modified, removed = [], [], []
    retries = 0
    while True:
        req = {'access_token':token, 'count':500}
        if cursor:
            req['cursor'] = cursor
        try:
            d = post('/transactions/sync', req)
        except RuntimeError as e:
            if 'TRANSACTIONS_SYNC_MUTATION_DURING_PAGINATION' in str(e) and retries < 3:
                retries += 1
                cursor = start
                added, modified, removed = [], [], []
                continue
            raise
        added.extend(d.get('added', []))
        modified.extend(d.get('modified', []))
        removed.extend(d.get('removed', []))
        cursor = d['next_cursor']
        if not d.get('has_more'):
            break
    # Data and cursor commit together. Failed writes replay the same page next run.
    with c:
        for aid, label in accounts.items():
            c.execute('UPDATE transactions SET item_id=?,account_name=? WHERE account_id=? AND (item_id IS NULL OR item_id=?)', (item_id,label,aid,item_id))
        for tx in added + modified:
            upsert(c, tx, accounts)
            c.execute('UPDATE transactions SET item_id=? WHERE transaction_id=?', (item_id,tx['transaction_id']))
        for tx in removed:
            c.execute('DELETE FROM transactions WHERE transaction_id=? AND item_id=?', (tx['transaction_id'],item_id))
        c.execute("INSERT INTO sync_state(item_id,cursor,last_success,error) VALUES(?,?,datetime('now'),'') ON CONFLICT(item_id) DO UPDATE SET cursor=excluded.cursor,last_success=excluded.last_success,error=''", (item_id,cursor))
    print(f'{name}: +{len(added)} ~{len(modified)} -{len(removed)}')

from performance_metrics import timed
@timed('transactions.refresh')
def main(request_refresh=False):
    from concurrent.futures import ThreadPoolExecutor
    # One refresh across processes; independent institutions use separate DB connections.
    with locked('sync.lock'):
        connected=list({i['item_id']:i for i in items() if i.get('products')!=['investments']}.values())
        with sqlite3.connect(DB,timeout=30) as c:init(c)
        def update(item):
            with sqlite3.connect(DB,timeout=30) as c:
                try:
                    if request_refresh:
                        try:post('/transactions/refresh',{'access_token':item['access_token']})
                        except (RuntimeError,requests.RequestException):pass
                    sync_item(c,item)
                except (RuntimeError,requests.RequestException,sqlite3.Error,KeyError,ValueError) as e:
                    c.rollback()
                    error=str(e) if isinstance(e,RuntimeError) else type(e).__name__
                    c.execute("INSERT INTO sync_state(item_id,error) VALUES(?,?) ON CONFLICT(item_id) DO UPDATE SET error=excluded.error",(item['item_id'],error))
                    print(f'{institution_name(item)}: sync failed ({error}). Other connections will continue.')
        if connected:
            with ThreadPoolExecutor(max_workers=min(3,len(connected))) as pool:list(pool.map(update,connected))
        with sqlite3.connect(DB,timeout=30) as c:reclassify_all(c)

if __name__=='__main__': main()
