"""Local, evidence-based memo reader for supported single-scope per-unit schemes.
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

# Keep heading recognition narrow: exactly a product column and a payout-rate
# column. Extra threshold/bonus columns and generic "model" are not evidence.
PRODUCT=r'(?:SMART\s*PHONES?|MOBILE\s*PHONES?|HANDSETS?|HP|AIOT)'
HEAD_RATE=r'(?:(?:BASE\s+)?(?:INCENTIVE(?:\s+RATE|\s+AMOUNT)?|RATE)(?:\s*\((?:PHP|₱|P)(?:\s*/\s*UNIT)?\))?(?:\s*(?:PER|/)\s*UNIT)?)'
def heading_scope(line):
    s=simple(line)
    m=re.fullmatch(r'(?:'+PRODUCT+r'\s+(?:MODELS?|SERIES|PRODUCTS?)|(?:MODELS?|SERIES)\s*\('+PRODUCT+r'\))\s*[:|]?\s+'+HEAD_RATE,s)
    if not m:return None
    return 'AIOT' if re.search(r'\bAIOT\b',s) else 'HP'

def table_headings(pages):
    return [(i,simple(line),scope) for i,page in enumerate(pages,1) for line in page.splitlines() if (scope:=heading_scope(line))]

BOUNDARY=re.compile(r'^(?:1\.[23](?:\b|\s)|PART\s*\d+\b|TERMS AND CONDITIONS\b|MECHANICS\b|PROGRAM (?:MECHANICS|GUIDELINES)\b|ELIGIBILITY\b|BONUS(?:ES)?\b|ADDITIONAL INCENTIVES?\b|CONDITIONS\b)')
RATE=re.compile(r'^(.*?)\s+(?:(?:PHP\.?|₱|P)\s*)?((?:[0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)(?:\.\d{1,2})?)(?:\s*(?:PER|/)\s*UNIT)?$')
def rate_rows(pages):
    rows=[];blocks=[];active=False;closed=False;last_scope=None;seen_pages=set()
    for pg,page in enumerate(pages,1):
        on_page=False
        for line in page.splitlines():
            s=simple(line)
            if not s:continue
            scope=heading_scope(line)
            if scope:
                if closed or (last_scope and scope!=last_scope):
                    blocks.append(f'Page {pg}: another rate table after a section boundary or different product scope. Review separately.')
                elif on_page:
                    blocks.append(f'Page {pg}: repeated rate heading on the same page; possible separate program.')
                active=True;on_page=True;last_scope=scope;seen_pages.add(pg);continue
            if active and BOUNDARY.match(s):
                active=False;closed=True;continue
            if not active:
                if closed and re.search(r'^(?:OTHER )?(?:PRO|NUMBER|C|NOTE) SERIES\s+',s) and RATE.fullmatch(s):
                    blocks.append(f'Page {pg}: possible rate outside the supported table: {s}')
                continue
            if not on_page:
                # Not safe to interpret a new page as a continuation without
                # its own explicit product/rate heading.
                if RATE.fullmatch(s):
                    blocks.append(f'Page {pg}: possible rate continuation without a repeated table heading: {s}')
                elif not re.fullmatch(r'(?:PAGE\s+)?\d+(?:\s+OF\s+\d+)?',s):
                    blocks.append(f'Page {pg}: unconfirmed continuation: {s}')
                continue
            if re.fullmatch(r'PAGE\s+\d+(?:\s+(?:OF|/)\s+\d+)?',s):continue
            m=RATE.fullmatch(s)
            if not m:blocks.append(f'Page {pg}: unparsed base-rate line: {s}');continue
            label=m[1].strip().rstrip('|').strip()
            val=amount(m[2].replace(',',''))
            # Never silently strip a date/threshold qualifier from a row.
            if not label or val is None or re.search(r'\b(?:JANUARY|FEBRUARY|MARCH|APRIL|MAY|JUNE|JULY|AUGUST|SEPTEMBER|OCTOBER|NOVEMBER|DECEMBER)\s+\d|\b(?:MINIMUM|AT LEAST|UP TO|ONLY IF|TARGET|TIER|BONUS|DEDUCTION)\b',label):
                blocks.append(f'Page {pg}: conditional or invalid base rate: {s}');continue
            rows.append({'label':label,'rate':str(val),'page':pg,'evidence':s})
    if not rows:blocks.append('No supported per-unit table extracted.')
    if not closed and rows:blocks.append('Rate table has no recognized end section; verify that no conditions or additional rows were omitted.')
    return rows,blocks

MON='(?:'+'|'.join(MONTHS)+')'
def date_value(month,day,year):return date(int(year),MONTHS.index(month)+1,int(day))
def explicit_dates(pages,district):
    issued=[];ranges=[];blockers=[];evidence=[]
    # Accept explicit labeled date/range forms only; never infer from filenames.
    for pg,page in enumerate(pages,1):
        for line in page.splitlines():
            s=simple(line)
            for m in re.finditer(r'^(?:DATE|ISSUE DATE|DATE ISSUED)\s*:\s*('+MON+r')\s+(\d{1,2}),?\s+(\d{4})\b',s):
                try:issued.append(date_value(*m.groups()));evidence.append({'page':pg,'field':'Issue date','evidence':s})
                except ValueError:blockers.append(f'Page {pg}: invalid issue date.')
            m=re.search(r'\b(?:PERIOD OF|INCENTIVE PERIOD\s*:|PROGRAM PERIOD\s*:|COVERAGE\s*:|VALIDITY\s*:)\s*('+MON+r')\s+(\d{4})\b',s)
            if m:
                y=int(m[2]);mo=MONTHS.index(m[1])+1
                try:ranges.append((date(y,mo,1),date(y,mo,monthrange(y,mo)[1])));evidence.append({'page':pg,'field':'Coverage','evidence':s})
                except ValueError:blockers.append(f'Page {pg}: invalid coverage month.')
            prefix=r'(?:DURATION OF THIS PROGRAM IS FROM|(?:INCENTIVE PERIOD|PROGRAM PERIOD|COVERAGE|VALIDITY|EFFECTIVE PERIOD)\s*:\s*(?:FROM\s+)?|SCHEME\s*\()'
            m=re.search(prefix+r'\s*('+MON+r')\s+(\d{1,2})\s*(?:TO|THROUGH|[-–—])\s*(?:('+MON+r')\s+)?(\d{1,2}),?\s*(\d{4})\b',s)
            if m:
                try:
                    a=date_value(m[1],m[2],m[5]);b=date_value(m[3] or m[1],m[4],m[5])
                    if a>b:raise ValueError()
                    ranges.append((a,b));evidence.append({'page':pg,'field':'Coverage','evidence':s})
                except ValueError:blockers.append(f'Page {pg}: invalid or reversed coverage dates.')
    if len(set(issued))>1:blockers.append('Conflicting printed issue dates.')
    if len(set(ranges))>1:blockers.append('Conflicting stated program coverage periods.')
    i=issued[0] if len(set(issued))==1 else None
    a,z=ranges[0] if len(set(ranges))==1 else (None,None)
    if not(i and a and z):blockers.append('Issue date or program coverage not reliably extracted.')
    elif i>a:blockers.append('Printed issue date is after coverage start; verify authorization/effective date before activation.')
    return i,a,z,blockers,evidence


def extract(data, filename='memo.pdf', policy=None, exact_models=(), pages=None):
    pages=read_pdf(data) if pages is None else pages
    from memo_policy import confirmed_document
    supplied=confirmed_document(policy,data,filename,pages)
    if supplied:return supplied
    text='\n'.join(simple(p) for p in pages)
    # A district appearing elsewhere in a memo can be an exclusion or recipient,
    # not its issuing district. Multiple explicit codes cannot be auto-selected.
    district_candidates=set(re.findall(r'\b(?:CVIS|NCR|WVIS|MIN|CLU|SLU)\b',text[:900]))
    district=next(iter(district_candidates)) if len(district_candidates)==1 else None
    blockers=[];notices=[];rules=[];dealer_allowlist=[]
    if district is None: blockers.append('District missing or ambiguous; verify the issuing district.')
    elif district not in ('CVIS','NCR','WVIS'): blockers.append('District identified but weekly eligibility mechanics are not yet supported by automatic extraction. Use a reviewed private memo reference.')
    rows,table_blocks=rate_rows(pages);blockers.extend(table_blocks)
    if any(not page.strip() for page in pages):blockers.append('One or more PDF pages contain no extractable text; review scanned or blank pages before activation.')
    # Explicit dictionary of known memo phrases. Values are match types and workbook keys.
    S=lambda x:('Series',x); C=lambda x:('Classification',x); M=lambda x:('Model',x); P=lambda x:('Prefix',x)
    mapping={compact(k):v for k,v in {
      'PRO SERIES':[S('Pro series')], 'NUMBER SERIES':[S('Number series')],
      'OTHER NUMBER SERIES':[S('Number series')], 'OTHER NUMBER PRO SERIES':[S('Pro series')],
      'C SERIES':[S('C series')], 'NOTE SERIES':[S('Note series')],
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
    issued,start,end,date_blocks,metadata_evidence=explicit_dates(pages,district)
    blockers.extend(date_blocks)
    # Flag additional payout mechanics that the per-unit engine cannot interpret.
    # The exact private reference path remains available for reviewed interpretations.
    for pg,page in enumerate(pages,1):
        for line in page.splitlines():
            v=simple(line)
            if re.search(r'\b(?:TIER(?:ED|S)?|MINIMUM (?:SALES|UNITS|QUANTITY)|AT LEAST \d+|FOR EVERY \d+|PER \d+ UNITS?|THRESHOLD|LESS THAN \d+|MORE THAN \d+|MAXIMUM (?:PAYOUT|INCENTIVE)|CAP(?:PED)? AT|DEDUCTION|PENALTY|PRORAT(?:E|ED|ION)|MULTIPLIER|ADDITIONAL (?:INCENTIVE|REWARD)|BONUS)\b',v):
                blockers.append(f'Page {pg}: additional payout mechanics need a reviewed interpretation: {v}')
    if district=='CVIS':
        # Explicit two-column roster in the supported CVIS memo layout. Never guess aliases.
        for page in pages:
            if 'PART4:PARTICIPATINGDEALERS' not in compact(page):continue
            started=False
            for line in page.splitlines():
                if 'DEALERNAMEDEALERNAME'==compact(line):started=True;continue
                if not started:continue
                if not line.strip():continue
                if compact(line).startswith(('THISMEMO','APPROVEDBY')) or BOUNDARY.match(simple(line)):break
                cells=[simple(x) for x in re.split(r'\s{8,}',line.strip()) if x.strip()]
                if len(cells)!=2:
                    blockers.append('Participating dealer roster has an ambiguous row; verify roster before activation.')
                    break
                dealer_allowlist.extend(cells)
        if not dealer_allowlist: notices.append('Participating dealer roster not reliably extracted; strict CVIS payouts stay on hold.')
        notices.append('Monthly 25-unit reward is separate from weekly base-rate processing. Verify participating dealer roster against the PDF.')
    elif district=='NCR':
        if 'NOT ALLOWED TO JOIN' in text and 'INCLUDED' in text: blockers.append('Dealer exclusion clause conflicts with included-dealer heading.')
        mechanics=re.search(r'DURATION OF THIS PROGRAM IS FROM ('+MON+r')',text)
        if mechanics and start and MONTHS.index(mechanics[1])+1!=start.month: blockers.append('Subject coverage conflicts with duration in mechanics.')
    elif district=='WVIS':
        notices.append('Sales-value bonuses and Credit Memo dealer exclusions require separate verification; not included in base-rate preview.')
    return {'file':filename,'sha256':hashlib.sha256(data).hexdigest(),'district':district,'issued':str(issued or ''),'start':str(start or ''),'end':str(end or ''),'source_rows':rows,'rules':rules,'blockers':list(dict.fromkeys(blockers)),'notices':notices,'pages':pages,'dealer_allowlist':sorted(set(dealer_allowlist)),'metadata_evidence':metadata_evidence}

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
    for e in memo.get('metadata_evidence',[]):write_row(p,[e['field']+' (page '+str(e['page'])+')',e['evidence']])
    for h in holds:write_row(p,['Hold',h])
    for h in memo['notices']:write_row(p,['Review',h])
    for r in unmatched:write_row(p,['Unmapped rule',r['value']])
    write_row(p,['Reminder','Unmatched products remain review items, not zero by default. No payout or activation from this workbook.']);style(p);p.column_dimensions['B'].width=100
    return book_bytes(b)
