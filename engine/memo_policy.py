"""Strictly data-only memo reference; exact confirmed interpretations are never embedded in the site."""
import json,re,hashlib
from datetime import date
from copy import deepcopy
from engine import amount,norm
TYPES={'Series','Classification','Model','Prefix'}
DISTRICTS={'MIN','NCR','CLU','SLU','CVIS','WVIS'}
def text(v,n=1000):
    if not isinstance(v,str) or len(v)>n or not v.strip():raise ValueError('Invalid memo reference text.')
    return v
def array(v,n):
    if not isinstance(v,list) or len(v)>n:raise ValueError('Invalid memo reference list.')
    return v
def load_policy(data):
    if not data or len(data)>2_000_000:raise ValueError('Memo reference is empty or too large.')
    try:p=json.loads(data)
    except (UnicodeError,ValueError):raise ValueError('Invalid memo reference JSON.')
    if not isinstance(p,dict) or set(p)!={'schema','label','mapping','documents'} or p['schema']!='fl-memo-policy-1':raise ValueError('Invalid memo reference schema.')
    text(p['label'],120)
    if not isinstance(p['mapping'],dict) or len(p['mapping'])>500 or not isinstance(p['documents'],dict) or len(p['documents'])>100:raise ValueError('Invalid memo reference mapping.')
    normalized={}
    for k,v in p['mapping'].items():
        text(k,500)
        key=re.sub(r'\s+','',norm(k))
        if not key or key in normalized:raise ValueError('Duplicate memo reference wording.')
        normalized[key]=v
        for pair in array(v,30):
            if len(array(pair,2))!=2 or pair[0] not in TYPES:raise ValueError('Invalid memo matching rule.')
            text(pair[1],250)
    for h,m in p['documents'].items():
        if not re.fullmatch(r'[a-f0-9]{64}',h) or not isinstance(m,dict) or m.get('district') not in DISTRICTS:raise ValueError('Invalid document reference.')
        if set(m)-{'district','issued','start','end','source_rows','rules','blockers','notices','dealer_allowlist','resolutions'}:raise ValueError('Unexpected document fields.')
        for k in ('issued','start','end'):date.fromisoformat(text(m.get(k),10))
        if m['start']>m['end']:raise ValueError('Invalid memo coverage.')
        for k in ('blockers','notices','dealer_allowlist'):
            for item in array(m.get(k,[]),5000):text(item,1000)
        for r in array(m.get('rules'),5000):
            if not isinstance(r,dict) or r.get('district')!=m['district'] or r.get('type') not in TYPES or amount(r.get('rate')) is None or not 1<=r.get('page',0)<=30:raise ValueError('Invalid referenced memo rate.')
            text(r.get('value'),250);text(r.get('evidence'),1000)
            if set(r)-{'district','type','value','rate','page','evidence','resolution'}:raise ValueError('Unexpected memo rule fields.')
        for r in array(m.get('source_rows'),5000):
            if not isinstance(r,dict) or set(r)!={'label','rate','page','evidence'} or amount(r.get('rate')) is None or not 1<=r.get('page',0)<=30:raise ValueError('Invalid source rate evidence.')
            text(r.get('label'),500);text(r.get('evidence'),1000)
        for r in array(m.get('resolutions',[]),100):
            if not isinstance(r,dict) or set(r)!={'original','interpretation'}:raise ValueError('Invalid memo review evidence.')
            text(r['original']);text(r['interpretation'])
    p['mapping']=normalized
    return p

def confirmed_document(policy,data,filename,pages):
    if not policy:return None
    h=hashlib.sha256(data).hexdigest()
    if h not in policy['documents']:return None
    m=deepcopy(policy['documents'][h]);m.update(file=filename,sha256=h,pages=pages)
    m.setdefault('dealer_allowlist',[]);m.setdefault('resolutions',[])
    m['notices'].append('Exact PDF matched a locally supplied reviewed reference. Verify the rates, scope and approval against the original PDF.')
    return m
