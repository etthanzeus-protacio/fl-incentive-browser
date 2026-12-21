"""Versioned, session-local memo rate activation. No external service or payout actions."""
from decimal import Decimal
from engine import norm, amount, read_book
from memo import preview
import hashlib,re,json

def source_hash(src):
    if hasattr(src,'getvalue'):return hashlib.sha256(src.getvalue()).hexdigest()
    if hasattr(src,'read'):
        pos=src.tell();src.seek(0);data=src.read();src.seek(pos);return hashlib.sha256(data).hexdigest()
    with open(src,'rb') as f:return hashlib.sha256(f.read()).hexdigest()

def catalog_hash(src):
    """Hash product identity/classification only, excluding weekly transactions, rates and payments.
    A changed product catalog requires a new reviewed rate version. Keep full source hash for audit.
    """
    if hasattr(src,'seek'):src.seek(0)
    book=read_book(src)
    try:
        specs={'Incentive Table (2)':(0,10,11,12),'Model Data':(0,1,2,4,5)};data={}
        for name,cols in specs.items():
            if name not in book.sheetnames:
                data[name]=None;continue
            sheet=book[name];sheet.reset_dimensions()
            data[name]=sorted([tuple(norm(r[i]) for i in cols) for r in sheet.iter_rows(min_row=2,max_col=max(cols)+1,values_only=True) if norm(r[0])])
        return hashlib.sha256(json.dumps(data,sort_keys=True,separators=(',',':')).encode()).hexdigest()
    finally:book.close()

def activate(master,memo,period,noncovered,reviewer,verified):
    if not verified or not str(reviewer).strip():raise ValueError('Rate review and reviewer required.')
    if hasattr(master,'seek'):master.seek(0)
    rows,holds,_=preview(master,memo,period)
    if holds:raise ValueError('Memo on hold: '+' | '.join(holds))
    if not rows:raise ValueError('No generated rates.')
    excluded={norm(x) for x in noncovered}; missing={norm(r['Model']) for r in rows if r['Draft rate'] is None}
    if excluded-missing:raise ValueError('Non-covered selections must be unmatched models only.')
    if missing-excluded:raise ValueError('Confirm non-coverage for every unmatched model or resolve the rule.')
    rates={}
    for r in rows:
        k=norm(r['Model']); val=Decimal(0) if k in excluded else amount(r['Draft rate'])
        if val is None or not k or k in rates:raise ValueError('Invalid or duplicate product in rate table.')
        rates[k]=str(val)
    snap={'period':period,'district':memo['district'],'sha256':memo['sha256'],'source':memo['file'],'reference_sha256':source_hash(master),'catalog_sha256':catalog_hash(master),'reviewer':str(reviewer).strip(),'rates':rates,'noncovered':sorted(excluded),'resolutions':memo.get('resolutions',[]),'dealer_allowlist':memo.get('dealer_allowlist',[]),'start':memo['start'],'end':memo['end']}
    if 'product_types' in memo:snap['product_types']=sorted(memo['product_types'])
    return snap

def validated_snapshots(snapshots,master,period):
    out={};digest=source_hash(master);catalog=catalog_hash(master)
    for s in snapshots:
        if s['period']!=period or (s.get('catalog_sha256')!=catalog if s.get('catalog_sha256') else s['reference_sha256']!=digest):raise ValueError('Active rates belong to a different month or changed product catalog. Re-verify them.')
        d=norm(s['district'])
        if d in out:raise ValueError('Multiple active memo versions for '+d)
        out[d]=s
    return out
