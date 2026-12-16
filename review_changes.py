"""Compare review advice locally so unchanged facts do not become new alerts."""
import re

def identity(item):return re.sub(r'[^a-z0-9]+',' ',item.get('title','').lower()).strip()
def previous_context(review):
    return {tab:[{k:i[k] for k in ('title','action','evidence_ids') if k in i} for i in review.get(tab,[])][:3] for tab in ('spending','investments','accounts')}
def annotate(review,previous,facts):
    for tab in ('spending','investments','accounts'):
        old={identity(item):item for item in (previous or {}).get(tab,[])}
        for item in review.get(tab,[]):
            match=old.get(identity(item))
            if not match:item['change']='New'
            else:
                keys=set(item.get('evidence_ids',[]))|set(match.get('evidence_ids',[]))
                same_facts=all(facts.get(k)==previous.get('evidence',{}).get(k) for k in keys)
                item['change']='Unchanged' if same_facts else 'Updated'
        review.setdefault(tab,[]).sort(key=lambda i:i['change']=='Unchanged')
    return review
