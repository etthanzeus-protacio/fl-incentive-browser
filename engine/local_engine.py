"""Stateless file-processing adapter for an in-browser Python worker.
No requests, database, OS file paths, live Google access, or persisted raw/payment data.
"""
import base64,csv,hashlib,json,re,zipfile
from collections import Counter
from datetime import datetime,timezone
from io import BytesIO,StringIO
from engine import read_book,norm,mapping,run,coverage_config,audit_zip,REQUIRED
from reference_bundle import extract_reference
from outputs import eligibility_and_payments,build_drafts,draft_zip,funding_groups
from memo import extract,preview,preview_xlsx,read_pdf
from activation import activate,validated_snapshots
from memo_policy import load_policy
from overrides import apply_zero_overrides
from catalog import list_groups,stage

DISTRICTS=('MIN','NCR','CLU','SLU','CVIS','WVIS')
MAX_FILE=40_000_000

def sha(b):return hashlib.sha256(b).hexdigest()
def canonical(obj):return json.dumps(obj,sort_keys=True,separators=(',',':'),default=str).encode()
def package(name,data):return {'name':name,'data':base64.b64encode(data).decode('ascii')}
def text(v,maxlen=20000):
    if not isinstance(v,str) or len(v)>maxlen:raise ValueError('Invalid text field or length.')
    return v.strip()
def period(v):
    if not isinstance(v,str) or not re.fullmatch(r'\d{4}-(0[1-9]|1[0-2])',v):raise ValueError('Select a valid incentive month.')
    return v
def lines(v,n):
    out=[]
    for line in text(v).splitlines():
        if not line.strip():continue
        p=[x.strip() for x in line.split('|',n-1)]
        if len(p)!=n or not all(p):raise ValueError('Invalid row: expected '+str(n)+' fields separated by |.')
        out.append(p)
    return out
def workbook_guard(data):
    if not data or len(data)>MAX_FILE:raise ValueError('Workbook is empty or exceeds 40 MB.')
    try:
        with zipfile.ZipFile(BytesIO(data)) as z:
            es=z.infolist()
            if len(es)>5000 or sum(x.file_size for x in es)>250_000_000 or any(x.file_size>100_000_000 for x in es):raise ValueError('Workbook expanded size exceeds limit.')
            if '[Content_Types].xml' not in z.namelist():raise ValueError('Invalid Excel workbook.')
    except zipfile.BadZipFile:raise ValueError('Invalid Excel workbook.')

def payment_rows(data,name):
    if len(data)>MAX_FILE or not data:raise ValueError('Payment file is empty or too large.')
    if name.lower().endswith('.csv'):
        try:rows=list(csv.reader(StringIO(data.decode('utf-8-sig'))))
        except (UnicodeDecodeError,csv.Error):raise ValueError('Payment CSV must be UTF-8.')
        if any(len(x)>2 for x in rows):raise ValueError('Export only columns A:B (FL No. and GCASH #).')
    elif name.lower().endswith(('.xlsx','.xlsm')):
        workbook_guard(data);b=read_book(BytesIO(data))
        try:
            sheet='SUMMARY' if 'SUMMARY' in b.sheetnames else 'GCash Data' if 'GCash Data' in b.sheetnames else b.sheetnames[0] if len(b.sheetnames)==1 else None
            if not sheet:raise ValueError('Payment worksheet SUMMARY or GCash Data missing.')
            s=b[sheet];s.reset_dimensions();rows=list(s.iter_rows(max_col=2,values_only=True))
        finally:b.close()
    else:raise ValueError('Payment reference must be XLSX, XLSM or UTF-8 CSV.')
    if not rows or tuple(rows[0])!=('FL No.','GCASH #'):raise ValueError('Expected headers FL No. and GCASH # in A1:B1.')
    if len(rows)>50000:raise ValueError('Payment reference row limit exceeded.')
    # Numeric account cells cannot preserve leading zeros; treat affected IDs as conflicts/holds.
    clean=[];invalid=set()
    for row in rows[1:]:
        key,acct=(list(row)+[None,None])[:2];k=norm(key)
        if not k:continue
        if isinstance(acct,str):clean.append((k,acct.strip()))
        elif acct is None:clean.append((k,''))
        else:invalid.add(k);clean.append((k,''))
    if not clean:raise ValueError('No usable payment reference rows.')
    pay,conflicts=mapping(clean,0,1);conflicts|=invalid
    return (pay,conflicts),{'source':'User-supplied local payment snapshot A:B','filename':name,'file_sha256':sha(data),'loaded_at_utc':datetime.now(timezone.utc).isoformat(),'reference_rows':len(clean),'conflicting_or_numeric_ids':len(conflicts)}

def classify_weekly_input(data,name):
    """Identify supported input types by exact header, never by filename alone."""
    ext=name.lower()
    if not data or len(data)>MAX_FILE:raise ValueError('File is empty or exceeds 40 MB.')
    if ext.endswith('.csv'):
        try:header=next(csv.reader(StringIO(data.decode('utf-8-sig'))),[])
        except (UnicodeDecodeError,csv.Error):raise ValueError('Payment CSV must be UTF-8.')
        if tuple(header)==('FL No.','GCASH #'):return {'kind':'payment'}
        raise ValueError('CSV is not the expected two-column payment reference.')
    if not ext.endswith(('.xlsx','.xlsm')):raise ValueError('Choose XLSX raw and XLSX/XLSM/CSV payment files.')
    workbook_guard(data)
    b=read_book(BytesIO(data))
    try:
        def header(sheet,max_col=None):
            sh=b[sheet];sh.reset_dimensions()
            return next(sh.iter_rows(min_row=1,max_row=1,max_col=max_col,values_only=True),())
        first=list(header(b.sheetnames[0]))
        names=[str(v).strip() if v is not None else '' for v in first]
        is_raw=all(h in names for h in REQUIRED)
        pay_sheet='SUMMARY' if 'SUMMARY' in b.sheetnames else 'GCash Data' if 'GCash Data' in b.sheetnames else b.sheetnames[0] if len(b.sheetnames)==1 else None
        is_payment=bool(pay_sheet and tuple(header(pay_sheet,2))==('FL No.','GCASH #'))
        if is_raw and is_payment:raise ValueError('Ambiguous workbook: contains both raw and payment headers. Export separate files.')
        if is_raw:
            if not ext.endswith('.xlsx'):raise ValueError('Raw query must be XLSX.')
            if len(set(h for h in names if h))!=sum(bool(h) for h in names):raise ValueError('Raw query has duplicate column headers.')
            return {'kind':'raw'}
        if is_payment:return {'kind':'payment'}
        raise ValueError('Unrecognized headers: expected K3 raw query or FL No. / GCASH # payment reference.')
    finally:b.close()


def period_file_names(files,month,week):
    """Apply the reviewed run period to all supporting-document members."""
    tag=f'FL_{month}_Week_{week}'
    result={}
    for name,data in files.items():
        if name.startswith('DRAFT_'):
            new='DRAFT_'+tag+'_'+name.removeprefix('DRAFT_')
        elif name.startswith('TEST_'):
            new='TEST_'+tag+'_'+name.removeprefix('TEST_')
        else:
            new=tag+'_'+name
        if new in result:raise ValueError('Duplicate supporting document filename.')
        result[new]=data
    return result


class LocalEngine:
    def __init__(self):self.clear()
    def clear(self):self.ref=None;self.ref_version=None;self.snapshots={};self.pending=None;self.profile=None;self.profile_id=None;self.payment=None;self.payment_meta=None;self.policy=None;self.policy_info=None;self.catalog_pending=None;self.catalog_edits=[];self.requires_memo=set()
    def summary(self):
        return {'reference_version':self.ref_version,'memos':[{'district':s['district'],'period':s['period'],'source':s['source'],'version':sha(canonical(s)),'rate_count':len(s['rates']),'product_types':s.get('product_types')} for s in sorted(self.snapshots.values(),key=lambda s:s['district'])],'profile':self.profile,'profile_id':self.profile_id,'payment':self.payment_meta,'memo_policy':self.policy_info,'catalog_edit_count':len(self.catalog_edits)}
    def require_ref(self):
        if not self.ref:raise ValueError('Load the reference catalog first.')
    def invalidate(self):self.profile=None;self.profile_id=None;self.pending=None
    def import_ref(self,data):
        workbook_guard(data);ref=extract_reference(BytesIO(data));self.clear();self.ref=ref;self.ref_version=sha(ref);return self.summary()
    def load_payment(self,data,name):
        self.payment=None;self.payment_meta=None
        p,m=payment_rows(data,name);self.payment=p;self.payment_meta=m;return self.summary()
    def import_policy(self,data,q):
        self.require_ref()
        if q.get('confirmed') is not True:raise ValueError('Confirm this is a trusted reviewed BOE memo reference.')
        p=load_policy(data);self.pending=None;self.policy=p;self.policy_info={'label':p['label'],'sha256':sha(data),'exact_documents':len(p['documents']),'phrases':len(p['mapping'])};return self.summary()
    def memo_preview(self,data,q):
        self.require_ref();self.pending=None;month=period(q.get('period'));name=text(q.get('filename',''),250)
        if not name.lower().endswith('.pdf') or not data.startswith(b'%PDF') or len(data)>15_000_000:raise ValueError('Select a valid PDF (up to 15 MB).')
        types=q.get('product_types'); pages=None
        if q.get('auto_scope') is True and types is not None:raise ValueError('Choose automatic scope or manual scope, not both.')
        # Re-selecting an exact already-reviewed PDF is not a new memo review.
        if q.get('auto_scope') is True:
            for snap in self.snapshots.values():
                if snap.get('period')==month and snap.get('sha256')==sha(data):
                    validated_snapshots([snap],BytesIO(self.ref),month)
                    return {'already_reviewed':True,'district':snap['district'],'product_types':snap.get('product_types',['HP']),'reviewer':snap['reviewer'],'start':snap['start'],'end':snap['end']}
            pages=read_pdf(data)
            headers=[' '.join(line.upper().split()) for page in pages for line in page.splitlines() if 'INCENTIVE' in line.upper() and ('AIOT MODEL' in line.upper() or 'SMARTPHONE MODEL' in line.upper())]
            # Only a single unambiguous supported heading permits an automatic scope suggestion.
            # New rates still require explicit review; this does not activate or infer non-coverage.
            if len(headers)!=1 or ('AIOT MODEL' in headers[0])==('SMARTPHONE MODEL' in headers[0]):
                return {'scope_required':True,'reason':'Product scope could not be determined from one unambiguous memo table. Choose the verified coverage and extract again.','headings':headers[:10]}
            types=['AIOT'] if 'AIOT MODEL' in headers[0] else ['HP']
        exact_models=set()
        if types is not None:
            if not isinstance(types,list) or not types or any(not isinstance(v,str) for v in types) or len(types)!=len(set(types)) or not set(types)<={'HP','AIOT'}:raise ValueError('Select and review memo product scope.')
            b=read_book(BytesIO(self.ref))
            try:
                sh=b['Incentive Table (2)'];sh.reset_dimensions()
                exact_models={norm(r[0]) for r in sh.iter_rows(min_row=2,max_col=11,values_only=True) if norm(r[10]) in types and norm(r[0])}
            finally:b.close()
        m=extract(data,name,self.policy,exact_models,pages=pages)

        if types is not None:
            if not isinstance(types,list) or not types or len(types)!=len(set(types)) or not set(types)<={'HP','AIOT'}:raise ValueError('Select and review memo product scope.')
            m['product_types']=sorted(types)
            headers=[' '.join(line.upper().split()) for page in m.get('pages',[]) for line in page.splitlines() if 'INCENTIVE' in line.upper() and ('AIOT MODEL' in line.upper() or 'SMARTPHONE MODEL' in line.upper())]
            aiot_headers=[h for h in headers if 'AIOT MODEL' in h]
            if 'AIOT' in types and not aiot_headers:m['blockers'].append('AIOT table heading not reliably identified. Review the source layout before activation.')
            if 'AIOT' not in types and aiot_headers:m['blockers'].append('AIOT table detected but AIOT not selected in product scope.')
            if 'HP' in types and 'AIOT' in types and not any('SMARTPHONE MODEL' in h for h in aiot_headers):m['blockers'].append('Separate HP and AIOT tables require program-specific review; this version cannot combine them automatically.')
            if len(headers)>1 and 'AIOT' in types:m['blockers'].append('Multiple product rate tables require program-specific review.')

        rows,holds,unmatched=preview(BytesIO(self.ref),m,month)
        token=sha(canonical({'ref':self.ref_version,'period':month,'sha':m['sha256'],'policy':self.policy_info,'product_types':types}))
        self.pending={'token':token,'month':month,'m':m,'ref':self.ref_version,'rows':rows,'holds':holds,'unmatched':unmatched}
        result={'token':token,'district':m['district'],'product_types':m.get('product_types',['HP']),'scope_inferred':q.get('auto_scope') is True,'issued':m['issued'],'start':m['start'],'end':m['end'],'holds':holds,'notices':m['notices'],'resolutions':m.get('resolutions',[]),'rows':rows,'dealer_allowlist':m.get('dealer_allowlist',[]),'counts':dict(Counter(x['Status'] for x in rows))}
        if q.get('lazy_download') is not True:result['download']=self.memo_preview_download({'token':token})['download']
        return result
    def memo_preview_download(self,q):
        pending=self.pending
        if not pending or q.get('token')!=pending['token'] or pending['ref']!=self.ref_version:raise ValueError('Extract the selected memo again before downloading preview.')
        return {'download':package('DRAFT_Incentive_Rates.xlsx',preview_xlsx(pending['m'],pending['rows'],pending['holds'],pending['unmatched'],pending['month']))}
    def memo_activate(self,q):
        self.require_ref();p=self.pending
        if not p or q.get('token')!=p['token'] or p['ref']!=self.ref_version:raise ValueError('Extract and review the current memo again.')
        approval=text(q.get('approval',''),500);reviewer=text(q.get('reviewer',''),120);nc=q.get('noncovered',[])
        if q.get('verified') is not True or not approval or not reviewer or not isinstance(nc,list) or any(not isinstance(x,str) for x in nc):raise ValueError('Memo review, reviewer, approval reference and exclusion selection required.')
        m=p['m'];snap=activate(BytesIO(self.ref),m,p['month'],nc,reviewer+' | '+approval,True);snap['private_memo_reference']=self.policy_info
        k=(snap['period'],snap['district']);previous=self.snapshots.get(k)
        if previous and previous.get('product_types',['HP'])!=snap.get('product_types',['HP']):
            raise ValueError('Different product scope already activated for this district/month. Separate concurrent programs require review; no existing memo was overwritten.')
        self.snapshots[k]=snap;self.requires_memo.discard(k);self.invalidate();return self.summary()
    def catalog_list(self):
        self.require_ref()
        return {'groups':list_groups(self.ref)}
    def catalog_context(self):
        return sha(canonical({'ref':self.ref_version,'profile':self.profile_id,'memos':[sha(canonical(s)) for s in self.snapshots.values()]}))
    def catalog_preview(self,q):
        self.require_ref();self.catalog_pending=None
        if len(self.catalog_edits)>=500:raise ValueError('Catalog edit limit reached. Start a reviewed source catalog.')
        data,stale,event=stage(self.ref,q,self.snapshots)
        token=sha(canonical({'context':self.catalog_context(),'event':event,'new_ref':sha(data)}))
        self.catalog_pending=(token,self.catalog_context(),data,stale,event)
        return {'token':token,'event':event,'invalidated':[{'period':m,'district':d} for m,d in stale]}
    def catalog_apply(self,q):
        if not self.catalog_pending or q.get('confirmed') is not True:raise ValueError('Preview and confirm the catalog edit first.')
        token,context,data,stale,event=self.catalog_pending
        if q.get('token')!=token or context!=self.catalog_context():raise ValueError('Catalog or setup changed. Preview the edit again.')
        old_profile=self.profile;old_ref=self.ref_version;self.catalog_pending=None
        self.ref=data;self.ref_version=sha(data);event=event|{'old_ref':old_ref,'new_ref':self.ref_version,'edited_at_utc':datetime.now(timezone.utc).isoformat(),'invalidated':[list(k) for k in stale]}
        self.catalog_edits.append(event);self.invalidate()
        for k in list(self.snapshots):
            if k in stale:del self.snapshots[k];self.requires_memo.add(k)
            else:
                snap=self.snapshots[k].copy();snap['catalog_sha256']=event['catalog_sha256'];snap['catalog_revision']=self.ref_version
                self.snapshots[k]=snap
        # Preserve reviewed rates/profile only when no rate catalog within that month's scope changed.
        if old_profile and not any(m==old_profile['period'] for m,d in stale):
            try:self.save_profile(old_profile)
            except ValueError:pass
        return self.summary()|{'review_required':old_profile if not self.profile else None,'invalidated':event['invalidated']}
    def validate_profile(self,q):
        self.require_ref();month=period(q.get('period'));active=q.get('active');inactive=q.get('inactive');exhaustive=q.get('exhaustive',[])
        for items in (active,inactive,exhaustive):
            if not isinstance(items,list) or any(not isinstance(x,str) for x in items) or len(set(items))!=len(items):raise ValueError('Invalid district selection.')
        if set(active)|set(inactive)!=set(DISTRICTS) or set(active)&set(inactive) or not active:raise ValueError('Review every district; select active or explicitly no memo.')
        if not set(exhaustive)<=set(active):raise ValueError('Exhaustive eligibility policy must belong to active districts.')
        if any(m==month for m,d in self.requires_memo):raise ValueError('Re-extract the memo(s) affected by the catalog change before saving: '+', '.join(sorted(d for m,d in self.requires_memo if m==month)))
        existing={d:s for (m,d),s in self.snapshots.items() if m==month}
        if set(existing)!=set(active):raise ValueError('Review and activate exactly one memo per active district; do not mark an activated district inactive.')
        snaps=[existing[d] for d in sorted(active)];validated_snapshots(snaps,BytesIO(self.ref),month)
        dealer=q.get('dealer_policy')
        if not isinstance(dealer,dict) or set(dealer)!=set(active):raise ValueError('Review dealer classes for every active district.')
        for d,v in dealer.items():
            if not isinstance(v,list) or any(x not in ('RKA','SME','RSME') for x in v) or len(v)!=len(set(v)):raise ValueError('Invalid dealer class selection.')
        scope=q.get('product_scope',{})
        excl=text(q.get('excluded',''));mat=text(q.get('material',''));config=coverage_config(month,active,inactive,lines(excl,2),lines(mat,3),scope)
        scope=config.get('product_scope',{})
        for d,snap in existing.items():
            declared=snap.get('product_types')
            if declared is not None and scope.get(d)!=declared:raise ValueError('Review the extracted product scope for '+d+'.')
            if declared is None and d in scope and scope[d]!=['HP']:raise ValueError('Legacy memo only has reviewed HP rates. Extract the applicable memo for a different scope.')

        if any(d not in active for d,_ in config['excluded']):raise ValueError('Model exclusions must belong to active districts.')
        mode=q.get('wvis_credit_mode','unverified');credit=text(q.get('credit',''))
        if mode not in ('unverified','none','excluded_list','eligible_list'):raise ValueError('Invalid WVIS Credit Memo setting.')
        if mode in ('excluded_list','eligible_list') and (not credit or len({norm(x) for x in credit.splitlines() if x.strip()})!=len([x for x in credit.splitlines() if x.strip()])):raise ValueError('Enter an explicit, non-duplicate reviewed dealer list.')
        if 'WVIS' in active and mode=='unverified':raise ValueError('Confirm WVIS Credit Memo evidence once for the month before saving.')
        if mode in ('unverified','none') and credit:raise ValueError('Clear the conflicting dealer list or select a reviewed list mode.')
        if q.get('confirmed') is not True:raise ValueError('Confirm the monthly setup against approved memo and dealer evidence.')
        reviewer=text(q.get('reviewer',''),120);approval=text(q.get('approval',''),500)
        if not (reviewer and approval):raise ValueError('Reviewer and approval reference required.')
        profile={'period':month,'ref_version':self.ref_version,'snapshot_versions':{d:sha(canonical(existing[d])) for d in sorted(active)},'active':sorted(active),'inactive':sorted(inactive),'exhaustive':sorted(exhaustive),'dealer_policy':dealer,'excluded':excl,'material':mat,'mapped_nlu':q.get('mapped_nlu') is True,'wvis_credit_mode':mode,'credit':credit,'reviewer':reviewer,'approval':approval,'confirmed':True}
        if scope:profile['product_scope']=scope
        if self.catalog_edits:profile['catalog_edit_digest']=sha(canonical(self.catalog_edits))
        return profile
    def save_profile(self,q):
        self.profile=self.validate_profile(q);self.profile_id=sha(canonical(self.profile));return self.summary()
    def assert_profile(self,month):
        if not self.profile or self.profile['period']!=month:raise ValueError('Complete reviewed monthly setup for the selected month.')
        if self.validate_profile(self.profile)!=self.profile or sha(canonical(self.profile))!=self.profile_id:raise ValueError('Saved setup changed; review it again.')
        return self.profile
    def export_setup(self):
        if not self.profile:raise ValueError('Save a monthly setup first.')
        self.assert_profile(self.profile['period'])
        # Only current reviewed month, minimized catalog and rates. No raw query/payment/memo PDF.
        payload={'schema':'fl-local-1','ref':base64.b64encode(self.ref).decode(),'ref_version':self.ref_version,'snapshots':[s for (m,d),s in self.snapshots.items() if m==self.profile['period']],'profile':self.profile,'profile_id':self.profile_id,'catalog_edits':self.catalog_edits}
        return {'setup':json.dumps(payload,separators=(',',':'),default=str)}
    def restore(self,data,reviewed_period=None):
        if len(data)>6_000_000:raise ValueError('Setup file too large.')
        a=json.loads(data)
        if a.get('schema')!='fl-local-1':raise ValueError('Invalid setup format.')
        ref=base64.b64decode(a['ref'],validate=True);workbook_guard(ref)
        if sha(ref)!=a['ref_version']:raise ValueError('Reference integrity check failed.')
        # Reject injected private sheets/records in a supposedly minimized catalog.
        b=read_book(BytesIO(ref))
        try:
            if set(b.sheetnames)!={'Districts & NKA','Model Data','PowerQuery','GCash Data','SD Ecomm Data','Incentive Table','Incentive Table (2)'}:raise ValueError('Invalid minimized catalog.')
            for n in ('GCash Data','SD Ecomm Data'):
                sh=b[n];sh.reset_dimensions()
                if any(any(x is not None for x in r) for r in sh.iter_rows(min_row=2,values_only=True)):raise ValueError('Stored setup must not include payment or legacy transaction records.')
        finally:b.close()
        tmp=LocalEngine();tmp.ref=ref;tmp.ref_version=a['ref_version']
        edits=a.get('catalog_edits',[])
        if not isinstance(edits,list) or len(edits)>500 or any(not isinstance(e,dict) for e in edits):raise ValueError('Invalid catalog audit.')
        tmp.catalog_edits=edits
        if not isinstance(a['snapshots'],list) or len(a['snapshots'])>6:raise ValueError('Invalid memo snapshots.')
        for s in a['snapshots']:
            k=(s['period'],s['district'])
            if k in tmp.snapshots:raise ValueError('Duplicate memo snapshots.')
            tmp.snapshots[k]=s
        p=tmp.validate_profile(a['profile'])
        if p!=a['profile'] or sha(canonical(p))!=a['profile_id']:raise ValueError('Setup integrity check failed.')
        # Only an explicitly remembered local-browser setup may resume its exact reviewed month.
        # A downloaded setup remains review-required.
        if reviewed_period is not None:
            if p['period']!=period(reviewed_period):raise ValueError('Saved setup is for a different month. Review the applicable monthly memos.')
            tmp.profile=p;tmp.profile_id=a['profile_id']
        else:tmp.profile=None;tmp.profile_id=None
        self.__dict__.update(tmp.__dict__)
        return self.summary()|{'review_required':None if self.profile else p}
    def process(self,data,q):
        month=period(q.get('period'));p=self.assert_profile(month);week=q.get('week');
        if type(week) is not int or not 1<=week<=6:raise ValueError('Select Week 1–6.')
        if not self.payment or q.get('payment_confirmed') is not True:raise ValueError('Load a current payment reference and confirm freshness for this run.')
        if q.get('confirmed') is not True:raise ValueError('Verify selected month and week before computing.')
        if q.get('confirmation_method')=='generate_click' and (q.get('profile_id')!=self.profile_id or q.get('payment_sha256')!=self.payment_meta['file_sha256']):raise ValueError('Weekly reference changed. Review the current run details.')
        workbook_guard(data);snaps=[self.snapshots[(month,d)] for d in p['active']];config=coverage_config(month,p['active'],p['inactive'],lines(p['excluded'],2),lines(p['material'],3),p.get('product_scope'))
        ref=BytesIO(self.ref);s,b,c=run(BytesIO(data),ref,False,coverage=config,verified_rates=snaps,segregate_mapped_nlu=p['mapped_nlu'])
        rows=eligibility_and_payments(c,ref,month,week,p['dealer_policy'],verified_rates=snaps,strict_memo=True,credit_memo_clear=p['credit'].splitlines(),exhaustive_dealer_policy=p['exhaustive'],payment_reference=self.payment,wvis_credit_mode=p['wvis_credit_mode'],wvis_credit_excluded=p['credit'].splitlines())
        rows=apply_zero_overrides(rows,lines(q.get('overrides',''),2),text(q.get('override_approval',''),500));d,files=build_drafts(rows,b,ref,month,week,snaps)
        provenance=self.payment_meta|{'freshness_confirmed':True,'confirmation_method':q.get('confirmation_method','explicit_flags'),'processed_at_utc':datetime.now(timezone.utc).isoformat()};s['payment_reference']=provenance;s['monthly_profile_id']=self.profile_id;s['monthly_profile']=p;s['raw_sha256']=sha(data)
        files['Payment_Reference_Provenance.json']=json.dumps(provenance,indent=2).encode();files['Monthly_Setup_Provenance.json']=json.dumps(p|{'id':self.profile_id},indent=2).encode()
        files['Catalog_Edit_Provenance.json']=json.dumps(self.catalog_edits,indent=2).encode()
        view=['Source row','Mapped district','Material Code','Unified model','Final draft incentive','Eligibility status','Payment status','Payment channel']
        # Show every blocker, including pre-cleaning and group identity conflicts. No payment IDs in the UI.
        _,payment_holds=funding_groups(rows);hold_rows={r['Source row'] for r in payment_holds}
        review=[]
        for r in rows:
            item={k:r.get(k) for k in view}
            if r['Source row'] in hold_rows and item['Payment status']=='Mapped':
                item['Payment status']='Review — conflicting payout identity/account'
            item['blocker']=r['Final draft incentive'] is None or r['Source row'] in hold_rows
            review.append(item)
        for reason in ('Missing IMEI','Conflicting duplicate'):
            for r in b.get(reason,[]):
                review.append({'Source row':r['Source row'],'Mapped district':None,'Unified model':r.get('Material Name'),'Final draft incentive':None,'Eligibility status':'Review — '+reason,'Payment status':'Not payable','Payment channel':None,'blocker':True})
        review.sort(key=lambda r:r['Source row'])
        named=period_file_names(files,month,week)
        return {'counts':s['counts'],'draft':d,'review':review,'payment_reference':provenance,'downloads':[package(f'DRAFT_FL_{month}_Week_{week}_Supporting_Documents.zip' if not d['blockers'] and d['draft_total']==d['funding_total'] and d['draft_total']>0 else f'TEST_FL_{month}_Week_{week}_Diagnostic_Only.zip',draft_zip(named)),package(f'FL_{month}_Week_{week}_Diagnostic_Audit.zip',audit_zip(s,b,rows))],'individual_downloads':[package(n,f) for n,f in named.items() if n.endswith('.xlsx')]}

SESSION=LocalEngine()
def dispatch(command,metadata='{}',file_bytes=b''):
    try:
        q=json.loads(metadata);data=bytes(file_bytes)
        if command=='status':r=SESSION.summary()
        elif command=='reset':SESSION.clear();r=SESSION.summary()
        elif command=='import_reference':r=SESSION.import_ref(data)
        elif command=='payment':r=SESSION.load_payment(data,text(q.get('filename',''),250))
        elif command=='classify_weekly_input':r=classify_weekly_input(data,text(q.get('filename',''),250))
        elif command=='clear_payment':SESSION.payment=None;SESSION.payment_meta=None;r=SESSION.summary()
        elif command=='import_policy':r=SESSION.import_policy(data,q)
        elif command=='memo_preview':r=SESSION.memo_preview(data,q)
        elif command=='memo_activate':r=SESSION.memo_activate(q)
        elif command=='memo_preview_download':r=SESSION.memo_preview_download(q)
        elif command=='catalog_list':r=SESSION.catalog_list()
        elif command=='catalog_preview':r=SESSION.catalog_preview(q)
        elif command=='catalog_apply':r=SESSION.catalog_apply(q)
        elif command=='save_profile':r=SESSION.save_profile(q)
        elif command=='export_setup':r=SESSION.export_setup()
        elif command=='restore_setup':r=SESSION.restore(data)
        elif command=='resume_local_setup':r=SESSION.restore(data,period(q.get('period')))
        elif command=='process':r=SESSION.process(data,q)
        else:raise ValueError('Unsupported operation.')
        return json.dumps({'ok':True,'result':r},default=str)
    except ValueError as e:return json.dumps({'ok':False,'error':str(e)[:500]})
    except Exception:return json.dumps({'ok':False,'error':'Unable to process file. Verify its format and the required fields.'})
