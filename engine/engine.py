"""FL incentive prototype: read-only source mapping, cleaning and diagnostic rates.
Not a production payout calculator. No uploaded files are persisted by this module.
"""
from collections import Counter, defaultdict
from decimal import Decimal, InvalidOperation
from io import BytesIO, StringIO
import csv, zipfile
import re
from openpyxl import load_workbook

REQUIRED = ('IMEI','Material Code','Area Grouping','month of Incentive')
NLU = {'ENLU','WNLU'}

def norm(v):
    if v is None: return ''
    if isinstance(v,float) and v.is_integer(): v=int(v)
    return str(v).strip().upper()

def amount(v):
    if isinstance(v,bool) or v is None or str(v).strip()=='': return None
    try:
        n=Decimal(str(v))
        return n if n.is_finite() and n>=0 else None
    except (InvalidOperation,ValueError): return None

def read_book(src):
    # Some K3 exports declare A1 despite containing complete data. Reset dimensions.
    return load_workbook(src,read_only=True,data_only=True,keep_links=False)

def sheet_rows(book,name):
    s=book[name]; s.reset_dimensions()
    return list(s.values)

def raw_records(src):
    b=read_book(src)
    try:
        s=b[b.sheetnames[0]]; s.reset_dimensions(); rows=list(s.values)
        if not rows: raise ValueError('Raw query is empty.')
        headers=[str(v).strip() if v is not None else '' for v in rows[0]]
        if len(set(h for h in headers if h))!=sum(bool(h) for h in headers): raise ValueError('Duplicate raw column headers.')
        missing=[h for h in REQUIRED if h not in headers]
        if missing: raise ValueError('Missing columns: '+', '.join(missing))
        return [dict(zip(headers,r))|{'Source row':i} for i,r in enumerate(rows[1:],2) if any(v is not None and str(v).strip() for v in r)]
    finally: b.close()

def clean(rows):
    groups=defaultdict(list)
    for r in rows: groups[norm(r.get('IMEI'))].append(r)
    conflicts={k for k,g in groups.items() if k and len({tuple((a,str(v)) for a,v in r.items() if a!='Source row') for r in g})>1}
    seen=set(); buckets=defaultdict(list)
    for r in rows:
        k=norm(r.get('IMEI')); area=norm(r.get('Area Grouping'))
        if not k: reason='Missing IMEI'
        elif k in conflicts: reason='Conflicting duplicate'
        elif k in seen: reason='Duplicate'
        elif norm(r.get('month of Incentive')): reason='Previously claimed'
        elif area in NLU: reason='NLU segregation'
        else: reason='Central candidate'
        if k: seen.add(k)
        buckets[reason].append(r)
    return dict(buckets)

def mapping(rows,k,v):
    out={}; conflicts=set()
    for r in rows:
        if len(r)<=max(k,v) or not norm(r[k]): continue
        key=norm(r[k]); value=r[v]
        if key in out and norm(out[key])!=norm(value): conflicts.add(key)
        else: out[key]=value
    return out,conflicts

def references(src):
    b=read_book(src)
    try:
        districts,dc=mapping(sheet_rows(b,'Districts & NKA')[1:],0,1)
        models,mc=mapping(sheet_rows(b,'Model Data')[1:],0,1)
        rates={}; rc=set(); s=b['PowerQuery']; s.reset_dimensions()
        for i,r in enumerate(s.iter_rows(max_col=5,values_only=True)):
            if i==0 or not norm(r[0]) or not norm(r[1]): continue
            key=(norm(r[0]),norm(r[1])); val=amount(r[2])
            if key in rates and rates[key]!=val: rc.add(key)
            else: rates[key]=val
        return districts,dc,models,mc,rates,rc
    finally: b.close()

def diagnose(buckets, refs):
    districts,dc,models,mc,rates,rc=refs; result=[]
    for r in buckets.get('Central candidate',[]):
        area=norm(r.get('Area Grouping')); material=norm(r.get('Material Code'))
        district=districts.get(area); model=models.get(material); key=(norm(model),norm(district)); rate=rates.get(key)
        if area in dc or material in mc or key in rc: state='Conflicting reference'; rate=None
        elif not district or not model: state='Unmapped reference'; rate=None
        elif key not in rates or rate is None: state='No numeric rate — confirm coverage'; rate=None
        elif rate==0: state='Zero reference rate — confirm coverage'
        else: state='Positive rate candidate — eligibility not verified'
        result.append(r|{'Mapped district':district,'Unified model':model,'District mapping valid':bool(district) and area not in dc,'Reference rate':rate,'Rate status':state})
    return result

def product_types(src):
    """Material type from Model Data; reject conflicting unified/catalog classification."""
    if hasattr(src,'seek'):src.seek(0)
    b=read_book(src)
    try:
        md=sheet_rows(b,'Model Data')[1:];mt,mc=mapping(md,0,4);ut,uc=mapping(md,1,4)
        ct,cc=mapping(sheet_rows(b,'Incentive Table (2)')[1:],0,10)
        return mt,mc,ut,uc,ct,cc
    finally:b.close()

def coverage_config(period, active=(), inactive=(), excluded=(), material_exclusions=(), product_scope=None):
    """Operator-confirmed memo scope for a specific month; never infer it from old rates."""
    if not re.fullmatch(r"[0-9]{4}-(0[1-9]|1[0-2])",str(period)):
        raise ValueError('Select a valid incentive month (YYYY-MM).')
    a={norm(v) for v in active if norm(v)}; i={norm(v) for v in inactive if norm(v)}
    if a&i: raise ValueError('District marked both active and inactive: '+', '.join(sorted(a&i)))
    x=set()
    for district,model in excluded:
        key=(norm(district),norm(model))
        if not all(key): raise ValueError('A product exclusion requires both district and unified model.')
        x.add(key)
    mx={}
    for district,code,reason in material_exclusions:
        key=(norm(district),norm(code)); reason=str(reason or '').strip()
        if not all(key) or not reason or key in mx: raise ValueError('Material exclusion requires unique district, exact code and reason.')
        if key[0] not in a: raise ValueError('Material exclusion must belong to an active district.')
        mx[key]=reason
    scope=product_scope or {}
    if not isinstance(scope,dict) or any(d not in a or not isinstance(v,list) or not v or len(v)!=len(set(v)) or not set(v)<={'HP','AIOT'} for d,v in scope.items()):
        raise ValueError('Invalid reviewed memo product scope.')
    result={'period':str(period),'active':sorted(a),'inactive':sorted(i),'excluded':sorted(x),'material_exclusions':[(d,c,mx[d,c]) for d,c in sorted(mx)]}
    if scope:result['product_scope']={d:sorted(v) for d,v in sorted(scope.items())}
    return result

def apply_coverage(candidates, config):
    active=set(config['active']); inactive=set(config['inactive']); excluded={tuple(x) for x in config['excluded']}
    out=[]
    mx={(d,c):why for d,c,why in config.get('material_exclusions',[])}
    for r in candidates:
        district=norm(r['Mapped district']); model=norm(r['Unified model']); rate=r['Reference rate']; key=(district,model)
        material_reason=mx.get((district,norm(r.get('Material Code'))))
        if material_reason and r.get('District mapping valid') is True and r['Rate status']!='Conflicting reference' and district in active:
            value=Decimal(0); status='Excluded — confirmed non-covered material code'
        elif r['Rate status'] in ('Conflicting reference','Unmapped reference'):
            value=None; status='Review — reference issue'
        elif district in inactive:
            value=Decimal(0); status='Excluded — no applicable district memo'
        elif key in excluded:
            value=Decimal(0); status='Excluded — product not covered'
        elif district in config.get('product_scope',{}) and not r.get('Verified product type'):
            value=None; status='Review — unknown or conflicting product classification'
        elif district in config.get('product_scope',{}) and r.get('Verified product type') not in config['product_scope'][district]:
            value=Decimal(0); status='Excluded — outside reviewed memo product scope'
        elif district not in active:
            value=None; status='Review — memo coverage unconfirmed'
        elif rate is None:
            value=None; status='Review — rate or product coverage unconfirmed'
        elif rate==0:
            value=Decimal(0); status='Zero verified reference rate'
        else:
            value=rate; status='Positive provisional amount — eligibility pending'
        out.append(r|{'Incentive month':config['period'],'Provisional incentive':value,'Coverage status':status,'Material exclusion reason':material_reason if status=='Excluded — confirmed non-covered material code' else None})
    return out

def benchmark(src, candidates):
    b=read_book(src)
    try:
        s=b['IMEI Data'];s.reset_dimensions(); rows=list(s.iter_rows(max_col=42,values_only=True)); h=[norm(v) for v in rows[0]]
        ix=h.index('IMEI'); ia=h.index('INCENTIVE'); filed={}; duplicates=0; zero_duplicates=0; invalid=0
        for r in rows[1:]:
            k=norm(r[ix]);
            if not k: continue
            v=amount(r[ia])
            if v is None: invalid+=1; continue
            if k in filed:
                if v==0 and filed[k]==0: zero_duplicates+=1; continue
                duplicates+=1; continue
            filed[k]=v
        if duplicates or invalid: raise ValueError('Benchmark contains positive/conflicting duplicate IMEIs or nonnumeric amounts.')
        results=[]; seen=set()
        for r in candidates:
            k=norm(r['IMEI']); seen.add(k); actual=filed.get(k); rate=r.get('Provisional incentive',r['Reference rate']); state=('Not in filed baseline' if k not in filed else 'Matched rate' if rate==actual else 'Rate mismatch')
            provisional=r.get('Provisional incentive')
            if 'Provisional incentive' in r:
                payout_state=('Review pending' if provisional is None else 'Matched filed amount' if k in filed and provisional==actual else 'Filed amount mismatch' if k in filed else 'Matched exclusion' if provisional==0 else 'Unexpected positive amount')
            else: payout_state='Not tested'
            results.append(r|{'Filed amount':actual,'Comparison':state,'Payout comparison':payout_state})
        return results,{'filed_count':len(filed),'duplicate_zero_rows_in_baseline':zero_duplicates,'filed_total':sum(filed.values(),Decimal(0)),'missing_candidates':len(set(filed)-seen),'matched_rates':sum(r['Comparison']=='Matched rate' for r in results),'rate_mismatches':sum(r['Comparison']=='Rate mismatch' for r in results),'not_filed':sum(r['Comparison']=='Not in filed baseline' for r in results),'payout_comparison':dict(Counter(r['Payout comparison'] for r in results))}
    finally: b.close()

def run(raw,master,compare=False,coverage=None,verified_rates=None,segregate_mapped_nlu=False):
    rows=raw_records(raw); buckets=clean(rows); refs=references(master)
    # Optional confirmed mapping, beyond the standard ENLU/WNLU area rule.
    if segregate_mapped_nlu:
        districts, conflicts=refs[:2]; central=buckets.get('Central candidate',[])
        extra=[r for r in central if norm(r.get('Area Grouping')) not in conflicts and norm(districts.get(norm(r.get('Area Grouping'))))=='NLU']
        buckets['Central candidate']=[r for r in central if r not in extra]
        if extra: buckets.setdefault('NLU segregation',[]).extend(extra)
    candidates=diagnose(buckets,refs); counts={k:len(v) for k,v in buckets.items()}; counts['Raw']=len(rows)
    summary={'counts':counts,'positive_rate_candidates':sum(r['Reference rate'] is not None and r['Reference rate']>0 for r in candidates),'candidate_rate_total':sum((r['Reference rate'] or Decimal(0) for r in candidates),Decimal(0))}
    if verified_rates:
        from activation import validated_snapshots
        active=validated_snapshots(verified_rates,master,coverage['period'])
        for r in candidates:
            d=norm(r['Mapped district']); model=norm(r['Unified model'])
            if d in active and r['Rate status'] not in ('Conflicting reference','Unmapped reference'):
                snap=active[d]; r['Original workbook rate']=r['Reference rate']; r['Reference rate']=amount(snap['rates'].get(model)); r['Memo source SHA256']=snap['sha256']; r['Rate status']='Verified memo rate' if r['Reference rate'] is not None else 'No verified memo rate'
        summary['activated_rate_sources']=[{k:v for k,v in s.items() if k!='rates'} for s in active.values()]
    if coverage is not None:
        config=coverage_config(coverage['period'],coverage['active'],coverage['inactive'],coverage['excluded'],coverage.get('material_exclusions',[]),coverage.get('product_scope'))
        if config.get('product_scope'):
            mt,mc,ut,uc,ct,cc=product_types(master)
            for r in candidates:
                d=norm(r['Mapped district']);material=norm(r.get('Material Code'));model=norm(r['Unified model'])
                if d in config['product_scope']:
                    typ=norm(mt.get(material)); r['Verified product type']=typ if typ in ('HP','AIOT') and typ==norm(ut.get(model)) and (model not in ct or typ==norm(ct.get(model))) and material not in mc and model not in uc and model not in cc else None
        candidates=apply_coverage(candidates,config)
        summary['coverage_config']=config
        summary['coverage_counts']=dict(Counter(r['Coverage status'] for r in candidates))
        summary['provisional_total']=sum((r['Provisional incentive'] or Decimal(0) for r in candidates),Decimal(0))
        summary['provisional_positive_count']=sum(r['Provisional incentive'] is not None and r['Provisional incentive']>0 for r in candidates)
        summary['coverage_review_count']=sum(r['Provisional incentive'] is None for r in candidates)
    if compare:
        if hasattr(master,'seek'): master.seek(0)
        candidates,baseline=benchmark(master,candidates); summary['benchmark']=baseline
        if coverage is not None: summary['provisional_difference']=summary['provisional_total']-baseline['filed_total']
    return summary,buckets,candidates

def csv_bytes(rows):
    if not rows:return b''
    headers=list(dict.fromkeys(k for r in rows for k in r if k)); buf=StringIO(); w=csv.DictWriter(buf,fieldnames=headers,extrasaction='ignore');w.writeheader()
    def safe(v):
        if v is None:return ''
        if isinstance(v,str) and v.lstrip().startswith(('=','+','-','@','\t','\r')):return "'"+v
        return v
    for r in rows:w.writerow({k:safe(v) for k,v in r.items()})
    return buf.getvalue().encode('utf-8-sig')

def audit_zip(summary,buckets,candidates):
    import json
    out=BytesIO()
    with zipfile.ZipFile(out,'w',zipfile.ZIP_DEFLATED) as z:
        z.writestr('summary.json',json.dumps(summary,default=str,indent=2))
        for name,rows in buckets.items():
            if name!='Central candidate':z.writestr(name.replace(' ','_')+'.csv',csv_bytes(rows))
        z.writestr('central_candidate_review.csv',csv_bytes(candidates))
        z.writestr('READ_ME.txt','Diagnostic output only. Not an approved payout or K3 import. IMEI and payment-related data must remain in authorized storage. Import IMEI columns as text in Excel. Memo scope is operator-confirmed, not automatically extracted. Remaining eligibility and final funding calculation have not been completed.')
    return out.getvalue()
