"""Small shared Responses API client with content caching and usage accounting."""
import hashlib,json,os,sqlite3,threading
from datetime import datetime,timezone
import requests
_active=set();_mutex=threading.Lock()

def init(c):
    c.execute('CREATE TABLE IF NOT EXISTS llm_cache(key TEXT PRIMARY KEY,feature TEXT,result TEXT,created TEXT)')
    c.execute('CREATE TABLE IF NOT EXISTS llm_usage(id INTEGER PRIMARY KEY,feature TEXT,model TEXT,created TEXT,input_tokens INTEGER,output_tokens INTEGER,cached_input_tokens INTEGER)')

def request_json(db,feature,payload,instructions,schema,limit=1600,cache=True,model=None,web_search=False):
    model=model or os.getenv('OPENAI_ASSIST_MODEL') or os.getenv('OPENAI_REVIEW_MODEL','gpt-5.4')
    encoded=json.dumps(payload,separators=(',',':'),ensure_ascii=False)
    key=hashlib.sha256(json.dumps([feature,model,payload,instructions,schema,limit,web_search],sort_keys=True).encode()).hexdigest()
    with sqlite3.connect(db) as c:
        init(c);row=c.execute('SELECT result FROM llm_cache WHERE key=?',(key,)).fetchone() if cache else None
    if row:
        result=json.loads(row[0]);result['cache_hit']=True;return result
    with _mutex:
        if key in _active:raise RuntimeError('This request is already running. Please wait.')
        _active.add(key)
    try:
        api_key=os.getenv('OPENAI_API_KEY')
        if not api_key:raise RuntimeError('Set OPENAI_API_KEY in ~/.env and restart the server.')
        extra={'tools':[{'type':'web_search'}],'tool_choice':'required','include':['web_search_call.action.sources'],'max_tool_calls':6} if web_search else {}
        try:
            response=requests.post('https://api.openai.com/v1/responses',headers={'Authorization':'Bearer '+api_key,'Content-Type':'application/json'},json={'model':model,'store':False,'instructions':instructions,'input':encoded,'max_output_tokens':limit,'text':{'format':{'type':'json_schema','name':'financial_answer','strict':True,'schema':schema}},**extra},timeout=(10,150))
        except requests.RequestException:raise RuntimeError('OpenAI could not be reached or timed out. Try again later.') from None
        if not response.ok:
            errors={401:'OpenAI API key was rejected.',403:'The API project cannot access this model.',429:'OpenAI quota or rate limit reached. Check API billing.'}
            raise RuntimeError(errors.get(response.status_code,'OpenAI request failed (HTTP '+str(response.status_code)+').'))
        try:body=response.json()
        except ValueError:raise RuntimeError('OpenAI returned an unreadable response.') from None
        if not isinstance(body,dict):raise RuntimeError('OpenAI returned an unreadable response.')
        usage=body.get('usage') or {};created=datetime.now(timezone.utc).isoformat()
        counts={k:usage.get(k) for k in ('input_tokens','output_tokens')};counts['cached_input_tokens']=(usage.get('input_tokens_details') or {}).get('cached_tokens')
        with sqlite3.connect(db) as c:
            init(c);c.execute('INSERT INTO llm_usage(feature,model,created,input_tokens,output_tokens,cached_input_tokens) VALUES(?,?,?,?,?,?)',(feature,model,created,counts['input_tokens'],counts['output_tokens'],counts['cached_input_tokens']))
        if body.get('status')!='completed':raise RuntimeError('OpenAI did not finish the answer within its limit. No result was saved.')
        text=''.join(p.get('text','') for i in body.get('output',[]) if i.get('type')=='message' for p in i.get('content',[]) if p.get('type')=='output_text')
        try:data=json.loads(text);validate(data,schema)
        except (ValueError,TypeError,KeyError):raise RuntimeError('OpenAI returned an invalid answer. No result was saved.') from None
        sources={}
        if web_search:
            from urllib.parse import urlparse
            for item in body.get('output',[]):
                action=item.get('action') or {}
                candidates=list(action.get('sources',[]))
                if action.get('url'):candidates.append({'url':action['url']})
                for content in item.get('content',[]):candidates+=content.get('annotations',[])
                for source in candidates:
                    url=source.get('url','')
                    if urlparse(url).scheme in ('http','https') and urlparse(url).hostname:sources[url]=source.get('title') or urlparse(url).hostname
            entries=data.get('stories',data.get('classifications',data.get('events',[])))
            accepted=[]
            for entry in entries:
                from urllib.parse import urlsplit,parse_qsl,urlencode
                def canonical(url):
                    parts=urlsplit(url);query=urlencode(sorted((k,v) for k,v in parse_qsl(parts.query) if not k.startswith('utm_')))
                    return (parts.hostname or '').removeprefix('www.')+parts.path.rstrip('/')+('?' +query if query else '') if hasattr(str,'removeprefix') else (parts.hostname or '').replace('www.','',1)+parts.path.rstrip('/')+('?' +query if query else '')
                match=next((url for url in sources if canonical(url)==canonical(entry.get('url',''))),None)
                if not match:continue
                entry['url']=match
                for asset in entry.get('assets',[]):
                    rating=next((url for url in sources if canonical(url)==canonical(asset.get('rating_url',''))),None)
                    asset['rating_url']=rating or ''
                    if not rating:asset['street']='Current analyst / institutional view not verified.'
                accepted.append(entry)
            if entries and not accepted:raise RuntimeError('No returned source could be verified against web-search results. Existing results were preserved.')
            if len(accepted)<len(entries):
                data['caveat']=(data.get('caveat','')+' Some entries were omitted because their source links could not be verified.').strip()
            entries[:]=accepted
        result={'data':data,'created':created,'model':model,'usage':counts,'cache_hit':False}
        if web_search:result['web_sources']=sources
        if cache:
            with sqlite3.connect(db) as c:c.execute('INSERT OR REPLACE INTO llm_cache VALUES(?,?,?,?)',(key,feature,json.dumps(result),created))
        return result
    finally:
        with _mutex:_active.discard(key)

def validate(value,schema):
    kind=schema['type']
    if kind=='object':
        if not isinstance(value,dict) or set(value)!=set(schema['properties']):raise ValueError()
        for k,v in value.items():validate(v,schema['properties'][k])
    elif kind=='array':
        if not isinstance(value,list) or not schema.get('minItems',0)<=len(value)<=schema.get('maxItems',100):raise ValueError()
        for v in value:validate(v,schema['items'])
    elif kind=='string':
        if not isinstance(value,str) or len(value)>12000:raise ValueError()
    else:raise ValueError()
    if 'enum' in schema and value not in schema['enum']:raise ValueError()

def object_schema(props):return {'type':'object','properties':props,'required':list(props),'additionalProperties':False}
def text_schema():return {'type':'string'}
def latest(c,feature):
    init(c);row=c.execute('SELECT result FROM llm_cache WHERE feature=? ORDER BY created DESC LIMIT 1',(feature,)).fetchone()
    return json.loads(row[0]) if row else None
