"""Local, layout-based memo reader for known HP schemes. Never activates ambiguous rates.
No external API, no OCR; unsupported layouts require manual review.
"""
from io import BytesIO
from datetime import date
from calendar import monthrange
import re, hashlib, json
from decimal import Decimal
from pypdf import PdfReader
from engine import norm, read_book, sheet_rows, amount

MONTHS='JANUARY FEBRUARY MARCH APRIL MAY JUNE JULY AUGUST SEPTEMBER OCTOBER NOVEMBER DECEMBER'.split()
def compact(v): return re.sub(r'\s+','',norm(v))
def simple(v): return ' '.join(norm(v).split())
def read_pdf(data):
    if len(data)>15_000_000: raise ValueError('PDF exceeds 15 MB.')
    p=PdfReader(BytesIO(data))
    if p.is_encrypted or len(p.pages)>30: raise ValueError('Encrypted PDF or over 30 pages; review manually.')
    return [x.extract_text(extraction_mode='layout') or '' for x in p.pages]

def extract(data, filename='memo.pdf', policy=None, exact_models=(), pages=None):
    pages=read_pdf(data) if pages is None else pages
    from memo_policy import confirmed_document
    supplied=confirmed_document(policy,data,filename,pages)
    if supplied:return supplied
    text='\n'.join(simple(p) for p in pages); lines=pages[0].splitlines() if pages else []
    district=next((d for d in ('CVIS','NCR','WVIS') if re.search(r'\b'+d+r'\b',text[:900])),None)
    blockers=[]; notices=[]; rows=[]; rules=[]; dealer_allowlist=[]
    if district is None: blockers.append('Unsupported memo layout or scanned PDF: manual transcription required.')
    # Known source headings, stop before bonuses or mechanics. Do not treat bonus figures as base rates.
    inside=False
    for line in lines:
        s=simple(line)
        if any(h in s for h in ('SMARTPHONE MODEL','AIOT MODEL')) and 'INCENTIVE' in s: inside=True; continue
        if inside and re.search(r'^(1\.[23]|PART\s*2|TERMS AND CONDITIONS)',s):break
        if not inside or not s:continue
        m=re.match(r'^(.*?)\s+(?:₱\s*|P\s*)?([0-9][0-9,]*(?:\.\d+)?)$',s)
        if not m: blockers.append('Unparsed base-rate line: '+s);continue
        label=m[1].strip(); label=re.sub(r'\s+(?:JANUARY|FEBRUARY|MARCH|APRIL|MAY|JUNE|JULY|AUGUST|SEPTEMBER|OCTOBER|NOVEMBER|DECEMBER)\s+\d{1,2}\s+TO\s+(?:JANUARY|FEBRUARY|MARCH|APRIL|MAY|JUNE|JULY|AUGUST|SEPTEMBER|OCTOBER|NOVEMBER|DECEMBER)\s+\d{1,2},\s*\d{4}$','',label)
        val=amount(m[2].replace(',',''))
        if val is None: blockers.append('Invalid amount: '+s);continue
        rows.append({'label':label,'rate':str(val),'page':1,'evidence':s})
    if not rows: blockers.append('No supported per-unit table extracted.')
    # Explicit dictionary of known memo phrases. Values are match types and workbook keys.
    S=lambda x:('Series',x); C=lambda x:('Classification',x); M=lambda x:('Model',x); P=lambda x:('Prefix',x)
    mapping={compact(k):v for k,v in {
      'PRO SERIES':[S('Pro series')], 'NUMBER SERIES':[S('Number series')],
      'OTHER NUMBER SERIES':[S('Number series')], 'OTHER NUMBER PRO SERIES':[S('Pro series')],
      'OTHER C SERIES':[S('C series')], 'OTHER NOTE SERIES':[S('Note series')],
      'OTHER NOTE, C SERIES':[S('Note series'),S('C series')],
    }.items()}
    if policy: mapping.update(policy['mapping'])
    seen={}
    for row in rows:
        matches=mapping.get(compact(row['label']))
        if matches is None and norm(row['label']) in exact_models:
            matches=[('Model',norm(row['label']))]  # Exact catalog identity only, never fuzzy alias.
        if matches is None: blockers.append('Unmapped memo wording: '+row['label']);continue
        for kind,key in matches:
            signature=(kind,compact(key)); rate=row['rate']
            if signature in seen:
                if seen[signature]!=rate: blockers.append('Conflicting rates: '+key)
                continue
            seen[signature]=rate
            rules.append({'district':district,'type':kind,'value':key,'rate':rate,'page':row['page'],'evidence':row['evidence']})
    # Date metadata is conservative: no guessed year or unsupported coverage.
    issued=None; start=None; end=None
    dm=re.search(r'\bDATE\s*:\s*('+'|'.join(MONTHS)+r')\s+(\d{1,2}),\s*(\d{4})',text)
    if dm:
        try: issued=date(int(dm[3]),MONTHS.index(dm[1])+1,int(dm[2]))
        except ValueError: pass
    if district=='CVIS':
        m=re.search(r'PERIOD OF ('+'|'.join(MONTHS)+r')\s+(\d{4})',text)
        if m:
            y=int(m[2]);mo=MONTHS.index(m[1])+1;start=date(y,mo,1);end=date(y,mo,monthrange(y,mo)[1])
        # Explicit two-column roster in the supported CVIS memo layout. Never guess aliases.
        for page in pages:
            if 'PART4:PARTICIPATINGDEALERS' not in compact(page):continue
            started=False
            for line in page.splitlines():
                if 'DEALERNAMEDEALERNAME'==compact(line):started=True;continue
                if not started:continue
                if not line.strip():break
                if compact(line).startswith(('THISMEMO','APPROVEDBY')):break
                dealer_allowlist.extend(simple(x) for x in re.split(r'\s{8,}',line.strip(),maxsplit=1) if x.strip())
        if not dealer_allowlist: notices.append('Participating dealer roster not reliably extracted; strict CVIS payouts stay on hold.')
        notices.append('Monthly 25-unit reward is separate from weekly base-rate processing. Verify participating dealer roster against the PDF.')
    elif district=='NCR':
        m=re.search(r'SCHEME\s*\(('+'|'.join(MONTHS)+r')\s+(\d+)\s*[-–]\s*(\d+),\s*(\d{4})\)',text)
        if m:
            mo=MONTHS.index(m[1])+1;start=date(int(m[4]),mo,int(m[2]));end=date(int(m[4]),mo,int(m[3]))
            mechanics=re.search(r'DURATION OF THIS PROGRAM IS FROM ('+'|'.join(MONTHS)+r')',text)
            if mechanics and MONTHS.index(mechanics[1])+1!=mo: blockers.append('Subject coverage conflicts with duration in mechanics.')
        if 'NOT ALLOWED TO JOIN' in text and 'INCLUDED' in text: blockers.append('Dealer exclusion clause conflicts with included-dealer heading.')
    elif district=='WVIS':
        m=re.search(r'DURATION OF THIS PROGRAM IS FROM ('+'|'.join(MONTHS)+r')\s+(\d+)\s+TO\s+('+'|'.join(MONTHS)+r')\s+(\d+),\s*(\d{4})',text)
        if m:
            y=int(m[5]);start=date(y,MONTHS.index(m[1])+1,int(m[2]));end=date(y,MONTHS.index(m[3])+1,int(m[4]))
        notices.append('Sales-value bonuses and Credit Memo dealer exclusions require separate verification; not included in base-rate preview.')
    if not (issued and start and end):blockers.append('Issue date or program coverage not reliably extracted.')
    elif issued>start:blockers.append('Printed issue date is after coverage start; verify authorization/effective date before activation.')
    return {'file':filename,'sha256':hashlib.sha256(data).hexdigest(),'district':district,'issued':str(issued or ''),'start':str(start or ''),'end':str(end or ''),'source_rows':rows,'rules':rules,'blockers':list(dict.fromkeys(blockers)),'notices':notices,'pages':pages,'dealer_allowlist':sorted(set(dealer_allowlist))}

def preview(master, memo, period):
    """All HP model rows, with old rate and draft rule result. Missing matches stay unresolved."""
    if not re.fullmatch(r'\d{4}-(0[1-9]|1[0-2])',period):raise ValueError('Invalid period.')
    if hasattr(master,'seek'):master.seek(0)
    b=read_book(master)
    try: rows=sheet_rows(b,'Incentive Table (2)')
    finally:b.close()
    types=memo.get('product_types',['HP']); district=memo['district']; h=[norm(v) for v in rows[0]]
    if not district or district not in h:raise ValueError('Memo district not mapped to reference.')
    ix=h.index(district); out=[]; matched=set()
    for r in rows[1:]:
        if len(r)<12 or norm(r[10]) not in types or not norm(r[0]):continue
        r=tuple(r)+(None,)*max(0,13-len(r))
        values={'Model':compact(r[0]),'Classification':compact(r[12]),'Series':compact(r[11])}
        found=[]
        for i,rule in enumerate(memo['rules']):
            typ=rule['type']; v=compact(rule['value'])
            hit=values['Model'].startswith(v) if typ=='Prefix' else values.get(typ)==v
            if hit:found.append(({'Model':4,'Prefix':3,'Classification':2,'Series':1}[typ],i,rule));matched.add(i)
        best=[x[2] for x in found if x[0]==max(y[0] for y in found)] if found else []
        rates={amount(x['rate']) for x in best}; proposed=next(iter(rates)) if len(rates)==1 else None
        old=amount(r[ix]); status='No rule — review' if not best else 'Conflicting or invalid rule' if proposed is None else 'Unchanged' if old==proposed else 'Proposed change'
        out.append({'District':district,'Model':r[0],'Product type':norm(r[10]),'Series':r[11],'Classification':r[12],'Existing rate':old,'Draft rate':proposed,'Status':status,'Rule evidence':' | '.join(x['evidence'] for x in best),'Page':', '.join(str(x) for x in sorted({rule.get('page',1) for rule in best})) if best else None})
    unmatched=[x for i,x in enumerate(memo['rules']) if i not in matched]
    y,m=map(int,period.split('-')); a=date(y,m,1); z=date(y,m,monthrange(y,m)[1]); holds=list(memo['blockers'])
    try:
        if date.fromisoformat(memo['start'])>a or date.fromisoformat(memo['end'])<z:holds.append('Memo does not cover entire selected month; date-specific review required.')
    except ValueError:holds.append('Coverage dates unresolved.')
    if not rows or set(types)-{r['Product type'] for r in out}:holds.append('Selected product scope has no corresponding classified catalog rows.')
    if 'AIOT' in types and not any(r['Product type']=='AIOT' and r['Draft rate'] is not None for r in out):holds.append('AIOT scope selected but no supported AIOT rate evidence was extracted.')
    if unmatched:holds.append('Some rules have no corresponding product in the reference.')
    if any(r['Status']=='Conflicting or invalid rule' for r in out):holds.append('Conflicting model rates.')
    return out,holds,unmatched

def preview_xlsx(memo, rows, holds, unmatched, period):
    from openpyxl import Workbook
    from outputs import write_row,style,book_bytes
    b=Workbook();s=b.active;s.title='Draft rates'
    cols=['District','Model','Product type','Series','Classification','Existing rate','Draft rate','Status','Rule evidence','Page'];write_row(s,cols)
    for r in rows:write_row(s,[r.get(k) for k in cols])
    style(s);s.auto_filter.ref=s.dimensions
    q=b.create_sheet('Extracted rules'); cols=['district','type','value','rate','page','evidence'];write_row(q,cols)
    for r in memo['rules']:write_row(q,[r.get(k) for k in cols])
    style(q)
    p=b.create_sheet('Review status');write_row(p,['Field','Value']);
    for k,v in [('Status','DRAFT — NOT ACTIVE'),('Month',period),('Source file',memo['file']),('SHA256',memo['sha256']),('Printed date',memo['issued']),('Start',memo['start']),('End',memo['end'])]:write_row(p,[k,v])
    for h in holds:write_row(p,['Hold',h])
    for h in memo['notices']:write_row(p,['Review',h])
    for r in unmatched:write_row(p,['Unmapped rule',r['value']])
    write_row(p,['Reminder','Unmatched products remain review items, not zero by default. No payout or activation from this workbook.']);style(p);p.column_dimensions['B'].width=100
    return book_bytes(b)
