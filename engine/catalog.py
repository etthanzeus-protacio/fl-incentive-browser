"""Explicitly reviewed edits to the minimized product catalog, never to approved rates."""
from collections import defaultdict
from io import BytesIO
from openpyxl import load_workbook
from engine import norm,raw_records,clean
from activation import catalog_hash

def groups(book):
    result={}; owners=defaultdict(set)
    def group(name):
        k=norm(name)
        return result.setdefault(k,{'model':str(name),'materials':[],'types':set(),'series':set(),'catalog_types':set(),'catalog_series':set(),'classes':set(),'catalog_rows':0})
    for r in book['Model Data'].iter_rows(min_row=2,values_only=True):
        if not norm(r[0]) or not norm(r[1]):continue
        g=group(r[1]);g['materials'].append(str(r[0]));g['types'].add(norm(r[4]));g['series'].add(str(r[2] or ''));owners[norm(r[0])].add(norm(r[1]))
    for r in book['Incentive Table (2)'].iter_rows(min_row=2,values_only=True):
        if not norm(r[0]):continue
        g=group(r[0]);g['catalog_rows']+=1;g['catalog_types'].add(norm(r[10]));g['catalog_series'].add(str(r[11] or ''));g['classes'].add(str(r[12] or ''))
    for g in result.values():
        alltypes=g['types']|g['catalog_types']; allseries={norm(v) for v in g['series']|g['catalog_series']}
        g['conflict']=bool(g['materials'] and (len(alltypes)!=1 or not alltypes<={'HP','AIOT'} or len(allseries)>1 or any(len(owners[norm(c)])>1 for c in g['materials']))) or g['catalog_rows']>1
        for k in ('types','series','catalog_types','catalog_series','classes'):g[k]=sorted(g[k])
    return result,owners

def list_groups(ref):
    b=load_workbook(BytesIO(ref),data_only=True)
    try:return sorted(groups(b)[0].values(),key=lambda g:(not g['conflict'],norm(g['model'])))
    finally:b.close()

def field(q,k,required=True):
    v=q.get(k,'')
    if not isinstance(v,str) or len(v)>250 or any(ord(c)<32 for c in v):raise ValueError('Invalid '+k+'.')
    v=v.strip()
    if required and not v:raise ValueError('Enter '+k+'.')
    return v

def set_text(cell,v):
    cell.value=v or None
    if v:cell.data_type='s'

def scoped_signature(book,types):
    return sorted(tuple(norm(r[i]) for i in (0,10,11,12)) for r in book['Incentive Table (2)'].iter_rows(min_row=2,values_only=True) if norm(r[0]) and norm(r[10]) in types)

def stage(ref,q,snapshots):
    model=field(q,'model');typ=field(q,'type');series=field(q,'series');classification=field(q,'classification',False);code=field(q,'code',False)
    reviewer=field(q,'reviewer');evidence=field(q,'evidence')
    if typ not in ('HP','AIOT'):raise ValueError('Choose a verified HP or AIOT classification.')
    b=load_workbook(BytesIO(ref),data_only=True)
    try:
        gs,owners=groups(b);key=norm(model);g=gs.get(key)
        if not g and not code:raise ValueError('New models require an exact material code.')
        if g and g['catalog_rows']>1:raise ValueError('Duplicate rate catalog models require a corrected source workbook.')
        if code and norm(code) in owners and owners[norm(code)]!={key}:raise ValueError('Material code already belongs to another model. Correct the source mapping first.')
        if g and any(owners[norm(c)]!={key} for c in g['materials']):raise ValueError('Conflicting material-to-model mapping requires a corrected source workbook.')
        before={k:scoped_signature(b,s.get('product_types',['HP'])) for k,s in snapshots.items()}
        sh=b['Model Data'];count=0
        if g:model=g['model']
        for row in sh.iter_rows(min_row=2):
            if norm(row[1].value)==key:
                set_text(row[2],series);set_text(row[4],typ);count+=1
        if code and norm(code) not in owners:
            idx=sh.max_row+1
            for col,val in [(1,code),(2,model),(3,series),(5,typ)]:set_text(sh.cell(idx,col),val)
            count+=1
        if not count:raise ValueError('Add at least one exact material code to this model.')
        sh=b['Incentive Table (2)'];rownum=next((i for i in range(2,sh.max_row+1) if norm(sh.cell(i,1).value)==key),None)
        if rownum is None:rownum=sh.max_row+1;set_text(sh.cell(rownum,1),model)
        for col,val in [(11,typ),(12,series),(13,classification)]:set_text(sh.cell(rownum,col),val)
        sh=b['Incentive Table']
        if not any(norm(sh.cell(i,1).value)==key for i in range(2,sh.max_row+1)):set_text(sh.cell(sh.max_row+1,1),model)
        stale=[k for k,s in snapshots.items() if s.get('product_types') is None or scoped_signature(b,s['product_types'])!=before[k]]
        new=groups(b)[0][key]
        if new['conflict']:raise ValueError('Classification remains inconsistent; verify the source catalog.')
        buf=BytesIO();b.save(buf);data=buf.getvalue()
        return data,stale,{'model':model,'before':g,'after':new,'added_material':code if code and norm(code) not in owners else None,'reviewer':reviewer,'evidence':evidence,'catalog_sha256':catalog_hash(BytesIO(data))}
    finally:b.close()


def scan_unknown_materials(ref, raw):
    """Read only central candidates. Return product metadata, never IMEIs or accounts.

    A same-name catalog match is merely a suggestion; no inferred model, rate,
    classification or material code is ever written here.
    """
    b=load_workbook(BytesIO(ref),data_only=True)
    try:gs,owners=groups(b)
    finally:b.close()
    unknown={}
    for row in clean(raw_records(BytesIO(raw))).get('Central candidate',[]):
        code=norm(row.get('Material Code'))
        if code in owners:continue
        item=unknown.setdefault(code,{'code':code,'names':set(),'count':0,'blank_name':False})
        name=str(row.get('Material Name') or '').strip()
        if name:item['names'].add(name[:250])
        if not name or len(name)>250:item['blank_name']=True
        item['count']+=1
    out=[]
    for key,item in sorted(unknown.items()):
        names=item['names']
        normalized={norm(n) for n in names}
        g=gs.get(next(iter(normalized))) if len(normalized)==1 and not item['blank_name'] else None
        candidate=g if g and not g['conflict'] and g['catalog_rows']==1 else None
        editable=bool(key and len(key)<=250 and not any(ord(c)<32 for c in key))
        out.append({'code':key,'names':sorted(names)[:5],'count':item['count'],
                    'multiple_names':len(normalized)>1 or item['blank_name'],
                    'editable':editable,'suggestion':candidate if editable else None})
    return {'total':len(out),'rows':out[:200],'more':max(0,len(out)-200)}
