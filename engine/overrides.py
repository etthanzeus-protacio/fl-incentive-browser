"""Conservative operator exclusions; no override may create or increase a payout."""
from decimal import Decimal
from engine import norm

def apply_zero_overrides(rows, entries, reviewer):
    if not entries:return rows
    if not str(reviewer).strip():raise ValueError('Reviewer is required for overrides.')
    by_id={}
    for serial,reason in entries:
        serial=norm(serial);reason=str(reason).strip()
        if not serial or not reason or serial in by_id:raise ValueError('Each override needs a unique IMEI and a reason.')
        by_id[serial]=reason
    seen=set();out=[]
    for r in rows:
        serial=norm(r['IMEI'])
        if serial not in by_id:out.append(r);continue
        if serial in seen:raise ValueError('Duplicate candidate cannot be overridden.')
        original=r['Final draft incentive']
        if original is None or original<=0:raise ValueError('Only positively validated rows can be manually excluded; resolve holds first.')
        seen.add(serial)
        out.append(r|{'Original draft incentive':original,'Final draft incentive':Decimal(0),'Eligibility status':'Excluded — operator override','Override reason':by_id[serial],'Override reviewer':str(reviewer).strip(),'Payment status':'Not payable'})
    if seen!=set(by_id):raise ValueError('Override references a serial absent from the current candidates.')
    return out
