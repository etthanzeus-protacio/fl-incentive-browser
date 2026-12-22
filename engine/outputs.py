"""Draft output module. No actual data bundled; no bank transfers or K3 writes."""
from collections import defaultdict, Counter
from datetime import datetime, date
from decimal import Decimal
from io import BytesIO
import re, zipfile
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side, Color
from openpyxl.utils import get_column_letter
from engine import norm, read_book, sheet_rows, mapping, amount

DEALER_COLS={'SLU':6,'WVIS':9,'NCR':12,'CVIS':15,'CLU':18}

def parse_payment(value):
    v=norm(value)
    if re.fullmatch(r'09\d{9}',v): return 'GCash',v
    m=re.fullmatch(r'(\d+)\s*/\s*(BDO|MARIBANK)',v)
    if m: return ('BDO' if m[2]=='BDO' else 'MariBank'),m[1]
    return None,None

def parse_date(v):
    if isinstance(v,datetime):return v.date()
    if isinstance(v,date):return v
    for fmt in ('%Y/%m/%d %H:%M:%S','%Y/%m/%d','%Y-%m-%d %H:%M:%S','%Y-%m-%d'):
        try:return datetime.strptime(str(v).strip(),fmt).date()
        except ValueError:pass
    return None

def output_refs(master):
    if hasattr(master,'seek'):master.seek(0)
    b=read_book(master)
    try:
        dr=sheet_rows(b,'Districts & NKA'); md=sheet_rows(b,'Model Data'); gc=sheet_rows(b,'GCash Data'); ec=sheet_rows(b,'SD Ecomm Data')
        nka,nc=mapping(dr,3,4); ecomm,ecf=mapping(ec[1:],0,1); series,sc=mapping(md[1:],1,2); payment,pc=mapping(gc[1:],0,1)
        dealers={d:mapping(dr,j,j+1) for d,j in DEALER_COLS.items()}
        return nka,nc,ecomm,ecf,series,sc,payment,pc,dealers
    finally:b.close()

def eligibility_and_payments(candidates, master, period, week, dealer_policy, verified_rates=(), strict_memo=False, credit_memo_clear=(), exhaustive_dealer_policy=(), payment_reference=None,wvis_credit_mode='eligible_list',wvis_credit_excluded=()):
    """Positive candidates only. Dealer allowlists are operator-confirmed per period.
    Month check intentionally does not impose week start: the filed example contains earlier scans/activations.
    Unknown policy or inputs hold the affected row. Payment details held separately from eligibility.
    """
    if not 1<=int(week)<=6:raise ValueError('Week must be 1–6.')
    nka,nc,ec,ecf,series,sc,payment,pc,dealers=output_refs(master)
    if payment_reference is not None:payment,pc=payment_reference
    snapshots={norm(x['district']):x for x in verified_rates}
    out=[]
    for r in candidates:
        a=r['Provisional incentive']; district=norm(r['Mapped district']); dealer=norm(r.get('Customer Short Name')); staff=norm(r.get('Staff No.')); doc=norm(r.get('DO BillNo')); model=norm(r['Unified model']); stock=norm(r.get('StockType'))
        flags=[]; exclusions=[]; dm,dc=dealers.get(district,({},set())); dt=norm(dm.get(dealer)); pay=payment.get(staff); ch,acct=parse_payment(pay); ptype='HP' if norm(r.get('Material Code')).startswith('HP.') else 'AIOT' if norm(r.get('Material Code')).startswith('ACSR.') else ''
        if r.get('Verified product type'):ptype=r['Verified product type']
        if a is None:flags.append(r['Coverage status'].removeprefix('Review — ') if r.get('Coverage status')=='Review — unknown or conflicting product classification' else 'Unresolved memo or rate')
        if a is not None and a>0:
            if not staff or not norm(r.get('Staff')):flags.append('Missing staff identity')
            elif staff[0].isdigit():exclusions.append('Promoter staff identifier')
            if stock and stock!='MULTIBRAND':exclusions.append('Non-multibrand stock')
            elif not stock:flags.append('Missing stock type')
            if not doc or (not strict_memo and doc in ecf):flags.append('Missing or conflicting DO reference')
            if not strict_memo and doc in ec and norm(ec[doc]):exclusions.append('E-commerce reference hit')
            if norm(r.get('ECOMM'))=='YES':exclusions.append('E-commerce source flag')
            elif norm(r.get('ECOMM'))!='NO':flags.append('Unrecognized ECOMM flag')
            if not dealer or dealer in nc:flags.append('Missing or conflicting dealer')
            if norm(nka.get(dealer))=='NKA':exclusions.append('NKA dealer')
            ds=[parse_date(r.get(k)) for k in ('Sales Date','Reg Time')] if ptype=='HP' else [parse_date(r.get('Sales Date'))]
            if not all(ds):flags.append('Missing/unrecognized date')
            elif any(d.strftime('%Y-%m')!=period for d in ds):flags.append('Date outside selected month — verify memo')
            if not ptype or model in sc or not norm(series.get(model)):flags.append('Product type/series unresolved')
            snap=snapshots.get(district)
            if snap:
                start=parse_date(snap.get('start'));end=parse_date(snap.get('end'))
                if not start or not end or not all(ds) or any(not start<=d<=end for d in ds):flags.append('Outside verified memo dates or missing evidence')
            if strict_memo and not snap:flags.append('No activated memo snapshot for positive transaction')
            if strict_memo and district=='CVIS' and snap:
                exact=lambda v:' '.join(norm(v).split())
                if exact(dealer) not in {exact(x) for x in snap.get('dealer_allowlist',[])}:flags.append('CVIS participating dealer not verified against memo roster')
            if strict_memo and district=='WVIS':
                if wvis_credit_mode=='none':pass # Explicitly reviewed, no Credit Memo dealers for this month.
                elif wvis_credit_mode=='excluded_list':
                    if dealer in {norm(x) for x in wvis_credit_excluded}:exclusions.append('WVIS Credit Memo dealer — confirmed exclusion')
                elif wvis_credit_mode!='eligible_list' or dealer not in {norm(x) for x in credit_memo_clear}:flags.append('WVIS Credit Memo participation not verified')
            if snap and district=='NCR':
                exact=lambda v: ' '.join(norm(v).split())
                if exact(dealer) not in {exact(x) for x in snap['dealer_allowlist']}:flags.append('NCR exclusive dealer match unresolved')
                if dt!='RKA':flags.append('NCR RKA classification not verified')
                flags.append('NCR receipt/activation evidence requires review; no automatic payment')
            allowed=dealer_policy.get(district)
            if allowed is None:flags.append('Dealer policy unconfirmed')
            elif dealer in dc:flags.append('Conflicting dealer classification')
            elif allowed and dt not in {norm(v) for v in allowed}:
                if district in {norm(v) for v in exhaustive_dealer_policy}: exclusions.append('Dealer outside verified exhaustive allowlist')
                else: flags.append('Dealer not on confirmed allowlist — review')
        if flags:final=None; status='Review — '+'; '.join(flags+exclusions)
        elif exclusions:final=Decimal(0);status='Excluded — '+'; '.join(exclusions)
        else:final=a;status='Eligible (draft)' if a and a>0 else r['Coverage status']
        pstatus='Not payable'
        if final and final>0:
            pstatus='Review — invalid/conflicting payment reference' if not ch or staff in pc else 'Mapped'
        out.append(r|{'Final draft incentive':final,'Eligibility status':status,'Payment status':pstatus,'Payment channel':ch,'Payment account':acct,'Payment reference':pay,'Series':series.get(model),'Product type':ptype,'Ecomm lookup':('#N/A' if strict_memo and norm(r.get('ECOMM'))=='NO' else ec.get(doc,'#N/A')),'NKA lookup':nka.get(dealer,'#N/A'),'Dealer lookups':{d:maps[0].get(dealer,'#N/A') for d,maps in dealers.items()},'Week':int(week)})
    return out

def funding_groups(rows):
    groups={}; holds=[]
    for r in rows:
        a=r['Final draft incentive']
        if not a or a<=0:continue
        if r['Payment status']!='Mapped':holds.append(r);continue
        # Match current pivot grain, not name alone. GCash Region=District; bank Region=Area Grouping (historical convention).
        key=tuple(norm(r.get(k)) for k in ('Mapped district','Area Grouping','Staff','Staff No.','Payment reference'))
        g=groups.setdefault(key,{'district':r['Mapped district'],'area':r['Area Grouping'],'staff':r['Staff'],'staff_id':r['Staff No.'],'reference':r['Payment reference'],'channel':r['Payment channel'],'account':r['Payment account'],'HP':Decimal(0),'AIOT':Decimal(0),'total':Decimal(0)})
        g[r['Product type']]+=a;g['total']+=a
    result=sorted(groups.values(),key=lambda g:tuple(norm(g[k]) for k in ('district','area','staff','staff_id')))
    # Prevent silent same-account payments to different identities, or multiple names for same staff.
    byaccount=defaultdict(set); bystaff=defaultdict(set)
    for g in result:
        byaccount[(g['channel'],g['account'])].add(norm(g['staff_id']));bystaff[norm(g['staff_id'])].add((norm(g['staff']),g['channel'],g['account']))
    conflicts={norm(g['staff_id']) for g in result if len(byaccount[(g['channel'],g['account'])])>1 or len(bystaff[norm(g['staff_id'])])>1}
    if conflicts:
        holds.extend(r for r in rows if (r['Final draft incentive'] or 0)>0 and norm(r.get('Staff No.')) in conflicts and r['Payment status']=='Mapped')
        result=[g for g in result if norm(g['staff_id']) not in conflicts]
    return result,holds

def write_row(s, values):
    s.append([float(v) if isinstance(v,Decimal) else v for v in values]);
    # All strings are literal, including serial numbers and formula-looking untrusted text.
    for c,v in zip(s[s.max_row],values):
        if isinstance(v,str):c.data_type='s'

def style(s,header_row=1):
    for c in s[header_row]:c.font=Font(bold=True,color='FFFFFF');c.fill=PatternFill('solid',fgColor='215746');c.alignment=Alignment(wrap_text=True)
    s.freeze_panes=f'A{header_row+1}'
    for j in range(1,s.max_column+1):s.column_dimensions[get_column_letter(j)].width=min(42,max(13,len(str(s.cell(header_row,j).value or ''))+3))

def book_bytes(b):
    f=BytesIO();b.save(f);return f.getvalue()

def funding_xlsx(groups,channel,period,week):
    b=Workbook();s=b.active;s.title=period[:4]+(' (2)' if channel!='GCash' else '');month=datetime.strptime(period,'%Y-%m').strftime('%B %Y')
    write_row(s,[]);write_row(s,[]);write_row(s,[f'Payables for  {period[:4]}']);write_row(s,['No.','Payee','Amount (PHP)','Purpose',None,'Bank Details',None,None,'Remarks','Dingtalk Reference','OAP Reference']);write_row(s,[None,None,None,'Region','Nature','Bank','Name from Masterlist/ AP LiSt','Gcash Number' if channel=='GCash' else 'Account Number']);write_row(s,[]);write_row(s,[None,'Gcash' if channel=='GCash' else channel])
    for i,g in enumerate(groups,1):
        region=g['district'] if channel=='GCash' else g['area'];write_row(s,[i,g['staff'],g['total'],region,'Incentives',channel.upper() if channel!='MariBank' else 'MariBank',g['staff'],g['account'],f'{region} FRONTLINER FOR {month} Week {week}'])
    write_row(s,[None,'Grand Total',sum((g['total'] for g in groups),Decimal(0))])
    # Reproduce observed original funding-template presentation, never copy source workbooks.
    # Keep the total immediately after data to avoid needless blank rows.
    black='FF000000';thin=Side(style='thin',color=black);grid=Border(left=thin,right=thin,top=thin,bottom=thin)
    plain=Font(name='Arial',size=10,color=black);bold=Font(name='Arial',size=10,bold=True,color=black)
    blue=PatternFill('solid',fgColor=Color(theme=4,tint=0.59999))
    accounting=r'_(* #,##0.00_);_(* \(#,##0.00\);_(* "-"??_);_(@_)'
    s['A3'].font=bold
    s['B7'].font=bold;s['B7'].fill=PatternFill('solid',fgColor='FFFFFF00')
    for row in s.iter_rows(min_row=4,max_row=5,max_col=11):
        for c in row:
            c.font=bold;c.border=grid;c.alignment=Alignment(horizontal='center',vertical='center',wrap_text=True)
    for span in ('A4:A5','B4:B5','C4:C5','D4:E4','F4:H4','I4:I5','J4:J5','K4:K5'):s.merge_cells(span)
    for row in s.iter_rows(min_row=8,max_row=s.max_row-1,max_col=11):
        for c in row:
            c.font=bold if c.column==1 else plain;c.border=grid;c.alignment=Alignment(vertical='center',horizontal='right' if c.column==3 else 'left' if c.column==8 else None)
            if c.column in (3,9):c.fill=blue
            if c.column==3:c.number_format=accounting
            if c.column==8:c.number_format='@'
    for c in s[s.max_row][:3]:c.font=bold;c.border=grid
    s.cell(s.max_row,3).number_format=accounting
    widths=[5.44,23.55,14.55,14.78,15.78,10.44,29.78,19,65.22,24.78,31.78]
    for j,w in enumerate(widths,1):s.column_dimensions[get_column_letter(j)].width=w
    s.freeze_panes={'GCash':'K8','BDO':'K7','MariBank':'K11'}[channel];s.row_dimensions[4].height=13.5;s.row_dimensions[5].height=30;s.row_dimensions[6].height=13.5;s.row_dimensions[7].height=15
    for i in range(8,s.max_row):s.row_dimensions[i].height=14.4
    s.row_dimensions[s.max_row].height=15
    s.print_title_rows='4:5';s.print_options.horizontalCentered=True
    return book_bytes(b)

def validate_funding_export(data,groups,channel,period,week):
    """Round-trip gate: every generated row, region, account, remark and total must match the computed groups."""
    month=datetime.strptime(period,'%Y-%m').strftime('%B %Y')
    expected=[]
    for i,g in enumerate(groups,1):
        region=g['district'] if channel=='GCash' else g['area']
        expected.append((i,norm(g['staff']),g['total'],norm(region),'INCENTIVES',norm(channel),norm(g['staff']),str(g['account']),norm(f'{region} FRONTLINER FOR {month} Week {week}')))
    b=read_book(BytesIO(data))
    try:
        sh=b.active;sh.reset_dimensions();actual=[];totals=[]
        for r in sh.iter_rows(min_row=8,max_col=11,values_only=True):
            if not any(v is not None for v in r):continue
            if r[0] is None and norm(r[1]) in ('TOTAL','GRAND TOTAL'):totals.append(amount(r[2]));continue
            if not isinstance(r[0],int) or not isinstance(r[7],str) or any(v is not None for v in r[9:]):raise ValueError('Funding export contains invalid row, account type or unexpected reference.')
            actual.append((r[0],norm(r[1]),amount(r[2]),norm(r[3]),norm(r[4]),norm(r[5]),norm(r[6]),r[7],norm(r[8])))
        if actual!=expected or totals!=[sum((g['total'] for g in groups),Decimal(0))]:raise ValueError('Funding export reconciliation failed: unexpected rows, amounts, region, account, remarks or total.')
    finally:b.close()
    return True

RAW_HEADERS=['IMEI','Existence','Material Code','Material Name','On-hand Status','Inventory Status','Customer','Warehouse','Area','Area Grouping','Staff No.','Staff','Sales Date','Store No.','Store','DO Approve Date','DO BillNo','DO CreateDate','Reg Time','Customer No.','Customer Short Name','StockType','type of seller','month of Incentive','incentive status','Gift','ECOMM']
DERIVED=['District','Model Name - Unified','Materialcode &  District','Ecomm','NKA','Gcash','Incentive','Series','Type','Week','CLU Dealer','CVIS Dealer','NCR Dealer','WVIS RKA','SLU RKA']
def payable_rows(rows):
    """Single export gate: only positive, unclaimed, unique IMEIs may get payout remarks."""
    selected=[r for r in rows if (r['Final draft incentive'] or 0)>0]
    ids=[norm(r.get('IMEI')) for r in selected]
    if any(not k for k in ids) or len(set(ids))!=len(ids):
        raise ValueError('Payout output contains missing or duplicate IMEIs.')
    if any(norm(r.get('month of Incentive')) for r in selected):
        raise ValueError('Previously remarked IMEI reached payout output.')
    return selected

def master_xlsx(rows,groups,master,verified_rates=()):
    b=Workbook();s=b.active;s.title='IMEI Data';write_row(s,RAW_HEADERS+DERIVED)
    for r in payable_rows(rows):
        write_row(s,[r.get(k) for k in RAW_HEADERS]+[r['Mapped district'],r['Unified model'],str(r['Unified model'])+str(r['Mapped district']),r['Ecomm lookup'],r['NKA lookup'],r['Payment reference'],r['Final draft incentive'],r['Series'],r['Product type'],r['Week']]+[r['Dealer lookups']['CLU'] if norm(r['Mapped district'])=='CLU' else None]+[r['Dealer lookups'][d] for d in ('CVIS','NCR','WVIS','SLU')]);s.cell(s.max_row,1).number_format='@'
    for c in s[1]:c.font=Font(name='Calibri',size=11,color='FF000000')
    raw_widths=[28.4414,9.4414,45.4414,41.332,19.332,14.6641,32.332,11.1094,20.6641,13.8867,12.7773,30.4414,17.5547,10.6641,52.8867,18.5547,23,18.5547,17.8867,28.4414,46.4414,10.8867,12.6641,18.1094,15.1094,11.332,4.4414,13.6641,38.332,50.5547,10.8867,5.5547,13,11.8867,13,None,12.1094,21.4414,16.1094,10.6641,14.4414,None]
    for j,w in enumerate(raw_widths,1):
        if w is not None:s.column_dimensions[get_column_letter(j)].width=w
    for c in s[1][27:]:c.fill=PatternFill('solid',fgColor=Color(theme=8))
    s.auto_filter.ref=s.dimensions
    p=b.create_sheet('Total Incentive');write_row(p,['ECOMM','No','Remove ecom']);write_row(p,['NKA','#N/A','Remove NKA']);write_row(p,['StockType','Multibrand']);write_row(p,[]);write_row(p,['Sum of Incentive',None,None,None,None,'Type']);types=[t for t in ('HP','AIOT') if any(g[t]>0 for g in groups)] or ['HP'];write_row(p,['District','Area Grouping','Staff','Staff No.','Gcash']+types+['Grand Total'])
    for g in groups:write_row(p,[g['district'],g['area'],g['staff'],g['staff_id'],g['reference']]+[g[t] for t in types]+[g['total']])
    write_row(p,['Grand Total',None,None,None,None]+[sum((g[t] for g in groups),Decimal(0)) for t in types]+[sum((g['total'] for g in groups),Decimal(0)) ])
    # Static values in the familiar pivot-style arrangement, not a live PivotTable.
    for j,w in enumerate([20.55,21.11,36.44,30,18.89,10.44,11.44,11.44,10.78],1):p.column_dimensions[get_column_letter(j)].width=w
    for i in (5,6,p.max_row):
        for c in p[i]:
            c.font=Font(name='Calibri',size=11,bold=True,color='FF000000')
            c.fill=PatternFill('solid',fgColor='FFDCE6F1')
    for row in p.iter_rows(min_row=7,max_row=p.max_row,min_col=6):
        for c in row:
            if isinstance(c.value,(int,float)):c.number_format='#,##0.00'

    if hasattr(master,'seek'):master.seek(0)
    ref=read_book(master)
    try:
        for name in ('Incentive Table','Model Data'):
            q=b.create_sheet(name)
            source=ref[name];source.reset_dimensions();original=list(source.iter_rows(max_col=9,values_only=True))
            for i,rr in enumerate(original):
                rr=list(rr)
                if name=='Incentive Table' and i>0:
                    for snap in verified_rates:
                        cols=[norm(x) for x in original[0]]; d=norm(snap['district']); k=norm(rr[0])
                        if d in cols and k in snap['rates']:
                            j=cols.index(d)
                            if len(rr)<=j:rr.extend([None]*(j+1-len(rr)))
                            rr[j]=Decimal(snap['rates'][k])
                write_row(q,rr)
            style(q);q.sheet_state='hidden'
    finally:ref.close()
    q=b.create_sheet('Draft status');write_row(q,['DRAFT ONLY — NOT FOR FILING']);write_row(q,['Static values, not the original macro/pivot workbook. Full memo dates, dealer mechanics and format validation pending.']);q.column_dimensions['A'].width=100
    return book_bytes(b)

def k3_xlsx(rows,period):
    b=Workbook();s=b.active;s.title='MEIIMPORT#Doc Header(FBillHead)';write_row(s,['FBillHead(RTA_t_IMEIDETAIL)','FBillNo','FREMARK1','FREMARK2','FREMARK3','FREMARK4']);write_row(s,['*Doc Header(No.)','*(Doc Header)SerialNo','(Doc Header)REMARK1','(Doc Header)REMARK2','(Doc Header)REMARK3','(Doc Header)REMARK4']);month=datetime.strptime(period,'%Y-%m').strftime('%B %Y')
    for i,r in enumerate(payable_rows(rows),1):write_row(s,[i,str(r['IMEI']),'Non-Promoter',month,'Normal',None]);s.cell(s.max_row,2).number_format='@'
    for row in s.iter_rows(min_row=1,max_row=2,max_col=6):
        for c in row:
            c.font=Font(name='SimSun',size=11,color='FF000000')
            if c.column in (1,2):c.fill=PatternFill('solid',fgColor='FFC5D9F1')
    for i in (1,2):s.row_dimensions[i].height=15
    for col in ('A','D','E'):s.column_dimensions[col].width=44
    q=b.create_sheet('Import Template Description',0)
    instructions=[
        '[Instruction for Use of Template]',
        '1. The signature inside the downloaded template is the ID of entity, please do not edit it.',
        '2. If column name in the downloaded template is ID of entity, please do not edit it.',
        '3. When entering template, there can be no blank row between entered data rows.',
        '4. No. signifies the relationsihp among data in each tab, data of each entry should use a No..',
        '5. In the mode of appending, please use natural numbers as S/N. For Document Header entity S/N, only fill in the entity S/N of present row.',
        '6. In the mode of overwriting, we suggest that you use files which export data by importing template as the import templete, Doc code as the unique ID of overwriting.',
        '7. For entity No. of key document body in the tab Document Header, please use natural numbers as No. which cannot be duplicated.',
        '8. Entity interval column in header tab is used to identify entity when importing data, please do not delete or enter data.',
        '9. In the mark (Null) of field name column of master data category, please do not enter data.',
        '10. Marked blue background and (*) are required, please fill in those.',
        '11. After enabling the multi-organization, under the importing mode of "Appending", column of the main business organization on doc header is required.',
        '12. After enabling the multi-organization, under the importing mode of "Overwriting", column value of the main business organization on doc header is not allowed to be changed.',
        '13. Org. can be blank under single organization.' ]
    for i,line in enumerate(instructions,7):q.cell(i,1,line);q.cell(i,1).alignment=Alignment(wrap_text=True,vertical='center');q.cell(i,1).font=Font(name='Microsoft Sans Serif',size=8.25);q.row_dimensions[i].height=32
    q.column_dimensions['A'].width=110;b.active=1
    return book_bytes(b)

def nlu_xlsx(rows):
    b=Workbook();s=b.active;s.title='NLU Segregation';write_row(s,RAW_HEADERS)
    for r in rows:write_row(s,[r.get(k) for k in RAW_HEADERS]);s.cell(s.max_row,1).number_format='@'
    style(s);return book_bytes(b)

def build_drafts(rows,buckets,master,period,week,verified_rates=()):
    payable_rows(rows)  # Fail closed before generating any draft.
    groups,holds=funding_groups(rows);review=sum(r['Final draft incentive'] is None for r in rows);total=sum((r['Final draft incentive'] or Decimal(0) for r in rows),Decimal(0));fund=sum((g['total'] for g in groups),Decimal(0)); blockers=review+len(holds)+sum(len(buckets.get(k,[])) for k in ('Missing IMEI','Conflicting duplicate'))
    summary={'draft_total':total,'funding_total':fund,'difference':total-fund,'positive_records':sum((r['Final draft incentive'] or 0)>0 for r in rows),'zero_incentive_records':sum(r['Final draft incentive']==0 for r in rows),'eligibility_reviews':review,'payment_holds':len(holds),'blockers':blockers,'channels':{ch:{'entries':sum(g['channel']==ch for g in groups),'amount':sum((g['total'] for g in groups if g['channel']==ch),Decimal(0))} for ch in ('GCash','BDO','MariBank')}}
    # Do not generate financial/import drafts if unresolved errors remain. NLU is separately available.
    files={'DRAFT_NLU_Segregation.xlsx':nlu_xlsx(buckets.get('NLU segregation',[]))}
    if not blockers and total==fund and total>0:
        files['DRAFT_Master_Sell_Out.xlsx']=master_xlsx(rows,groups,master,verified_rates)
        for ch in ('GCash','BDO','MariBank'):
            gg=[g for g in groups if g['channel']==ch]
            if gg:
                data=funding_xlsx(gg,ch,period,week)
                validate_funding_export(data,gg,ch,period,week)
                files[f'DRAFT_{ch}_Funding.xlsx']=data
        files['DRAFT_K3_IMEI_Import_DO_NOT_IMPORT.xlsx']=k3_xlsx(rows,period)
    from engine import csv_bytes
    nonpayable=[r for r in rows if r['Final draft incentive'] is None or r['Final draft incentive']==0]
    if nonpayable:
        files['TEST_Nonpayable_Review.csv']=csv_bytes([{k:r.get(k) for k in ('Source row','IMEI','Mapped district','Unified model','Reference rate','Material Code','Material exclusion reason','Final draft incentive','Eligibility status','Override reason')} for r in nonpayable])
    if any('Override reason' in r for r in rows):
        from engine import csv_bytes
        files['TEST_Override_Audit.csv']=csv_bytes([{k:r.get(k) for k in ('IMEI','Original draft incentive','Final draft incentive','Override reason','Override reviewer')} for r in rows if 'Override reason' in r])
    if verified_rates:
        import json
        files['TEST_Verified_Rate_Snapshots.json']=json.dumps(list(verified_rates),indent=2).encode('utf-8')
    return summary,files

def draft_zip(files):
    b=BytesIO()
    with zipfile.ZipFile(b,'w',zipfile.ZIP_DEFLATED) as z:
        for name,data in files.items():z.writestr(name,data)
        z.writestr('READ_FIRST.txt','TEST DRAFTS ONLY — not authorized for filing, payment or K3 import. Static output layout prototype; official template formatting, full eligibility and memo validity must still be verified. Keep confidential data within authorized storage.')
    return b.getvalue()
