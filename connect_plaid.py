import os
import secrets
import re
import sqlite3
from pathlib import Path
from flask import Blueprint, Flask, jsonify, request, render_template, session
import requests
from dotenv import load_dotenv
from plaid_store import items, save_item, institution_name

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / '.env')
load_dotenv(Path.home() / '.env')
ENV = os.getenv('PLAID_ENV', 'production')
BASE = {'sandbox':'https://sandbox.plaid.com', 'development':'https://development.plaid.com', 'production':'https://production.plaid.com'}[ENV]
connections = Blueprint('connections', __name__)

def post(path, payload):
    r = requests.post(BASE + path, json={**payload, 'client_id':os.environ['PLAID_CLIENT_ID'], 'secret':os.environ['PLAID_SECRET']}, timeout=60)
    if not r.ok:
        raise RuntimeError(f"Plaid {r.json().get('error_code', 'REQUEST_FAILED')}")
    return r.json()

@connections.before_request
def csrf_check():
    if request.method == 'POST' and (not session.get('csrf') or not secrets.compare_digest(request.headers.get('X-CSRF-Token') or request.form.get('csrf',''), session['csrf'])):
        return jsonify(error='Reload the connection page and try again.'), 403

@connections.get('/')
def home():
    from flask import url_for
    session.setdefault('csrf', secrets.token_urlsafe(32))
    import account_names
    from dashboard import DB
    import wealth as wealth_data
    with sqlite3.connect(DB) as c:
        named_accounts=account_names.accounts(c)
        wealth=wealth_data.report(c)
    import local_backups
    setup_issues=[]
    with sqlite3.connect(DB) as c:
        if c.execute("SELECT 1 FROM sqlite_master WHERE name='ai_reviews'").fetchone():
            row=c.execute('SELECT data FROM ai_reviews WHERE data IS NOT NULL ORDER BY created DESC LIMIT 1').fetchone()
            if row:
                import json,action_details
                setup_issues=action_details.partition(json.loads(row[0])).get('accounts',[])
    return render_template('connections.html',local_backups=local_backups.listing(DB),setup_issues=setup_issues, wealth=wealth,named_accounts=named_accounts,nickname_url=url_for('connections.nickname'),connected=[{'id':i['item_id'],'name':institution_name(i),'products':sorted(set(i.get('products') or ['transactions']) | ({'investments'} if any(x in institution_name(i).lower() for x in ('schwab','interactive','fidelity','ibkr')) else set()))} for i in items()], csrf=session['csrf'], link_url=url_for('connections.link_token'), exchange_url=url_for('connections.exchange'))

@connections.post('/nickname')
def nickname():
    from dashboard import DB
    from flask import abort,redirect,url_for
    import account_names
    aid=request.form.get('account_id','');value=request.form.get('nickname','').strip()
    if len(value)>80:abort(400)
    with sqlite3.connect(DB) as c:
        if aid not in {a['id'] for a in account_names.accounts(c)}:abort(400)
        if value:c.execute('INSERT OR REPLACE INTO account_nicknames VALUES(?,?)',(aid,value))
        else:c.execute('DELETE FROM account_nicknames WHERE account_id=?',(aid,))
    target=request.form.get('return_to','/connections/')
    if target not in ('/connections/','/investments/'):target='/connections/'
    return redirect(target+'?names_updated=1')

@connections.post('/link-token')
def link_token():
    try:
        b = request.get_json()
        payload = {'user':{'client_user_id':'personal-finance-local'}, 'client_name':'Personal Finance Dashboard', 'country_codes':['US'], 'language':'en'}
        product=b.get('product','transactions')
        if product not in ('transactions','investments'): return jsonify(error='Unknown product'),400
        customization=os.getenv('PLAID_LINK_CUSTOMIZATION_NAME','').strip()
        if customization: payload['link_customization_name']=customization
        item_id = b.get('item_id')
        if item_id:
            item = next((i for i in items() if i['item_id'] == item_id), None)
            if not item:
                return jsonify(error='Unknown connection'), 404
            payload['access_token'] = item['access_token']
            if product=='investments': payload['additional_consented_products']=['investments']
        else:
            payload['products']=[product]
            if product=='transactions': payload['transactions']={'days_requested':730}
        d = post('/link/token/create', payload)
        session['link_product'] = product
        session['link_item_id'] = item_id
        session['link_active'] = True
        return jsonify(link_token=d['link_token'])
    except (RuntimeError, requests.RequestException, KeyError, ValueError):
        return jsonify(error='Could not open Plaid. Check credentials, product access, and connectivity.'), 502

@connections.post('/exchange')
def exchange():
    try:
        b = request.get_json()
        if not session.get('link_active') or b.get('item_id') != session.get('link_item_id'):
            return jsonify(error='Start a new connection attempt.'), 400
        if b.get('item_id'):
            # Update mode retains the original token and cursor.
            if session.get('link_product')=='investments':
                existing=next((i for i in items() if i['item_id']==b['item_id']),None)
                if existing:
                    try:
                        post('/investments/holdings/get',{'access_token':existing['access_token']})
                    except RuntimeError as e:
                        code=str(e).removeprefix('Plaid ') if hasattr(str,'removeprefix') else str(e).replace('Plaid ','',1)
                        if not re.fullmatch('[A-Z_]+',code):code='REQUEST_FAILED'
                        session.pop('link_active',None)
                        if code=='ADDITIONAL_CONSENT_REQUIRED':
                            return jsonify(error='IBKR/Schwab login completed, but Plaid did not grant investment-data access. Investment consent is still missing. Check this Link attempt in Plaid Dashboard logs; see the troubleshooting guide below.',code=code),409
                        if code=='PRODUCT_NOT_READY':
                            return jsonify(ok=True,warning=True,message='Plaid is still preparing investment data. Return to Investments and refresh holdings shortly.'),200
                        return jsonify(error='Investment access could not be verified: '+code+'. The existing connection is preserved.',code=code),502
                    existing['products']=sorted(set(existing.get('products',['transactions']))|{'investments'})
                    save_item(existing)
            session.pop('link_active', None)
            return jsonify(ok=True)
        d = post('/item/public_token/exchange', {'public_token':b['public_token']})
        # Persist the exchanged token before optional institution lookup can fail.
        saved = {'access_token':d['access_token'], 'item_id':d['item_id'], 'institution':None,'products':[session.get('link_product','transactions')]}
        save_item(saved)
        # Institution identity comes from Plaid, not browser-provided metadata.
        try:
            info = post('/item/get', {'access_token':d['access_token']})['item']
            institution = None
            if info.get('institution_id'):
                inst = post('/institutions/get_by_id', {'institution_id':info['institution_id'], 'country_codes':['US']})['institution']
                institution = {'institution_id':inst['institution_id'], 'name':inst['name']}
            save_item({'access_token':d['access_token'], 'item_id':d['item_id'], 'institution':institution,'products':saved['products']})
        except (RuntimeError, requests.RequestException, KeyError, ValueError):
            pass  # The connection is already safely saved.
        session.pop('link_active', None)
        return jsonify(ok=True)
    except (RuntimeError, requests.RequestException, KeyError, ValueError):
        return jsonify(error='Could not save the connection. Try again or check Plaid access.'), 502

app = Flask(__name__)
app.secret_key = secrets.token_hex(32)
app.register_blueprint(connections)
if __name__ == '__main__':
    print('Open http://127.0.0.1:8765')
    app.run(host='127.0.0.1', port=8765, debug=False)
