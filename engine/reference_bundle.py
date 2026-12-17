"""One-time reference import for the FL engine. Application-internal workbook adapter.
Never store raw transactions, filed IMEIs, macros, hidden history or full GCash masterlists.
Only enable the private store on approved persistent storage behind authenticated access.
"""
from io import BytesIO
from pathlib import Path
from datetime import datetime, timezone
import hashlib, os, tempfile, re
from engine import read_book, norm
from openpyxl import Workbook
from outputs import write_row, book_bytes

# Explicit column allowlist: engine and rate catalog only. GCash A:B for authorized historical tests only.
SHEETS={'Districts & NKA':20,'Model Data':7,'PowerQuery':3,'GCash Data':2,
        'SD Ecomm Data':2,'Incentive Table':9,'Incentive Table (2)':13}

def extract_reference(source, *, include_payments=False, include_legacy_ecomm=False, synthetic=False):
    b=read_book(source)
    try:
        missing=set(SHEETS)-set(b.sheetnames)
        if not include_legacy_ecomm and not synthetic:missing.discard('SD Ecomm Data')
        if not include_payments:missing.discard('GCash Data')
        if synthetic: missing.discard('Incentive Table (2)')
        if missing: raise ValueError('Missing reference sheets: '+', '.join(sorted(missing)))
        # Header contract: avoid silently replacing the catalog with a misaligned workbook.
        if not synthetic:
            specs={'Districts & NKA':{0:('REGION','AREA'),1:('DISTRICT',)},'Model Data':{0:('MATERIAL CODE','MATERIAL'),1:('MATERIAL','UNIFIED'),2:('SERIES',)},'PowerQuery':{0:('MODEL',),1:('DISTRICT',),2:('VALUE','RATE')},'Incentive Table':{0:('CODE',),1:('MIN',),2:('NCR',),3:('CLU',),4:('WNLU',),5:('ENLU',),6:('SLU',),7:('CVIS',),8:('WVIS',)},'Incentive Table (2)':{0:('CODE',),7:('CVIS',),8:('WVIS',),10:('HP/AIOT',),11:('SERIES',),12:('CLASSIFICATION',)}}
            for name,cols in specs.items():
                sh=b[name];sh.reset_dimensions();it=sh.iter_rows(max_col=max(cols)+1,values_only=True);head=next(it,());second=next(it,())
                if not second or not norm(second[0]) or any(i>=len(head) or norm(head[i]) not in expected for i,expected in cols.items()):raise ValueError('Reference sheet header or first data row is invalid: '+name)
        out=Workbook();out.remove(out.active)
        for name,width in SHEETS.items():
            q=out.create_sheet(name)
            if name=='GCash Data' and not include_payments:
                write_row(q,['FL No.','GCASH #']);continue
            if name=='SD Ecomm Data' and not include_legacy_ecomm and not synthetic:
                write_row(q,['Doc No.','E-COMM']);continue
            if name=='Incentive Table (2)' and name not in b.sheetnames and synthetic:
                # The original public fixture had only two synthetic products and no classification tab.
                # Build a classification table ONLY for that fixture; never infer real catalog attributes.
                write_row(q,['Code','MIN','NCR','CLU','WNLU','ENLU','SLU','CVIS','WVIS','SRP','HP/AIOT','Series','Classification'])
                write_row(q,['HP.Demo One',None,None,None,None,None,300,200,None,None,'HP','Number series','Demo One'])
                write_row(q,['HP.Demo Two',None,None,None,None,None,None,None,100,None,'HP','C series','Demo Two'])
                write_row(q,['HP.Demo Three',None,None,None,None,None,None,None,None,None,'HP','Note series','Demo Three'])
                continue
            sh=b[name];sh.reset_dimensions()
            for row in sh.iter_rows(max_col=width,values_only=True):
                # Preserve exact reference strings and cached scalar values; no formula or macro copy.
                write_row(q,row)
            if synthetic and name=='Model Data':
                write_row(q,['HP.DEMO3','HP.Demo Three','Note series',None,'HP','Demo',None])
            if synthetic and name=='Incentive Table':
                write_row(q,['HP.Demo Three',None,None,None])
        return book_bytes(out)
    finally:b.close()

def digest(data): return hashlib.sha256(data).hexdigest()

def _atomic(path,data):
    fd,temp=tempfile.mkstemp(dir=path.parent,prefix='.fl-')
    try:
        with os.fdopen(fd,'wb') as f:f.write(data);f.flush();os.fsync(f.fileno())
        os.replace(temp,path)
    finally:
        if os.path.exists(temp):os.unlink(temp)

def save_reference(directory,source):
    """Private, authenticated admin import. Does not store account data. Immutable versions."""
    root=Path(directory);root.mkdir(parents=True,exist_ok=True,mode=0o700)
    data=extract_reference(source);version=digest(data)
    _atomic(root/(version+'.xlsx'),data)
    _atomic(root/'current.txt',version.encode('ascii'))
    return version

def current_reference(directory):
    p=Path(directory)/'current.txt'
    if not p.is_file():raise ValueError('No saved reference. Administrator must initialize the catalog.')
    version=p.read_text().strip()
    if not re.fullmatch('[a-f0-9]{64}',version):raise ValueError('Invalid reference pointer.')
    return version

def load_reference(directory,expected=None):
    version=current_reference(directory)
    if expected is not None and expected!=version:raise ValueError('Reference changed. Refresh and review before proceeding.')
    data=(Path(directory)/(version+'.xlsx')).read_bytes()
    if digest(data)!=version:raise ValueError('Stored reference integrity check failed.')
    return BytesIO(data),version
