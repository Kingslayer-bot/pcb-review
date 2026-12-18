"""Check fully specified evidence records; never authorize fabrication or energization."""
from decimal import Decimal
from itertools import combinations
import math



OK='MATCHES_DECLARED_BOUNDS'
BAD='VIOLATION'
WAIT='UNKNOWN'

def name(x):
    if type(x) is not str or not x.strip() or x != x.strip(): raise ValueError('identity or evidence missing')
    return x
def num(x):
    if type(x) not in (int,float,Decimal): raise ValueError('not a real quantity')
    d=Decimal(str(x))
    if not d.is_finite(): raise ValueError('quantity is nonfinite')
    return d
def interval(x, nonnegative=False):
    if type(x) is not list or len(x)!=2: raise ValueError('expected [lower, upper]')
    lo,hi=map(num,x)
    if lo>hi or nonnegative and lo<0: raise ValueError('invalid interval')
    return lo,hi
def plus(xs):
    xs=list(xs)
    return sum(x[0] for x in xs),sum(x[1] for x in xs)
def sub(x,y): return x[0]-y[1],x[1]-y[0]
def times(x,y):
    p=[a*b for a in x for b in y]
    return min(p),max(p)
def inside(x,y):
    if x[0]>=y[0] and x[1]<=y[1]:return OK
    if x[0]>y[1] or x[1]<y[0]:return BAD
    return WAIT
def le(x,y):
    return OK if x[1]<=y[0] else BAD if x[0]>y[1] else WAIT
def combine(states):
    return BAD if BAD in states else WAIT if WAIT in states else OK
def respond(status, reason='', **values):
    return dict(status=status, reason=reason, physical_acceptance=False, **values)
def proofs(r, keys):
    for k in keys:
        p=r['proof'][k]
        if type(p) is not dict or p.get('confirmed') is not True: raise ValueError('missing or invalid proof '+k)
        name(p.get('evidence'))
def balance(a,b,budget):
    t=num(budget)
    if t<0:raise ValueError('negative KCL budget')
    return inside(sub(a,b),(-t,t))
def branch_list(rows, ids, with_v=False):
    if type(rows) is not list or not rows: raise ValueError('missing branch list')
    out=[]
    for q in rows:
        id=name(q['id'])
        if id in ids:raise ValueError('duplicate branch identity')
        ids.add(id)
        out.append((interval(q['current_A'], not with_v),interval(q['voltage_V'] if with_v else q['derated_A'],not with_v)))
    return out
def quantity_record(r,keys):
    for k in ('design_revision','fixture','work_condition','measurement_window'):
        name(r['identity'][k])
    proofs(r,keys)
def capacity(r):
    quantity_record(r,['complete_cut','no_bypass','direction_checked','same_window','comparable_derating','ranges_traceable','budget_preapproved'])
    target=interval(r['demand_A'],True)
    if target[0]<=0: return respond(WAIT,'no independently verified nonzero load')
    poles=r['poles']
    if type(poles) is not dict or set(poles)!= {'positive','return'}:raise ValueError('need both poles')
    ids=set(); state=[]; totals=[target]
    for key in ('positive','return'):
        q=poles[key]; common=interval(q['shared_derated_A'],True); branches=branch_list(q['branches'],ids)
        cap=plus(y for x,y in branches); measured=plus(x for x,y in branches)
        totals.append(measured)
        state.extend((le(target,common),le(target,cap),le(measured,common),balance(measured,target,r['kcl_budget_A'])))
        state.extend(le(x,y) for x,y in branches)
    if combine(state)==OK and max(x[0] for x in totals)>min(x[1] for x in totals):
        return respond(WAIT,'independent intervals have no KCL solution even though budgets passed')
    return respond(combine(state),'both poles, common segments, individual measurements and declared KCL budget')
def cut(r):
    quantity_record(r,['complete_cut','no_bypass','direction_checked','same_window','common_reference','ranges_traceable','budget_preapproved'])
    if r.get('mode')!='dc':return respond(WAIT,'dynamic waveforms need aligned integration, not DC records')
    ids=set(); p=branch_list(r['positive'],ids,True); n=branch_list(r['return'],ids,True)
    ip=plus(x for x,v in p); ir=plus(x for x,v in n)
    state=balance(ip,ir,r['kcl_budget_A'])
    if state!=OK:return respond(state,'KCL residual interval fails or overlaps the declared budget')
    if max(ip[0],ir[0])>min(ip[1],ir[1]):
        return respond(WAIT,'independent intervals have no KCL solution; power bound depends on chosen reference')
    w=sub(plus(times(x,v) for x,v in p),plus(times(x,v) for x,v in n))
    return respond(OK,'calculation interval only',power_W=list(map(str,w)))
def harness(r):
    proofs(r,['both_ends_isolated','fixture_identity','end_views','continuity_and_isolation_criteria','complete_scan'])
    if type(r['terminals']) is not list or type(r['expected_pairs']) is not list or type(r['observations']) is not list:raise ValueError('invalid scan table')
    nodes=list(map(name,r['terminals']))
    if len(set(nodes))!=len(nodes) or len(nodes)<2:raise ValueError('invalid or repeated terminals')
    sides=r['end_sides']
    if (type(sides) is not dict or set(sides)!=set(nodes) or
        any(type(v) is not str or v not in ('first','second') for v in sides.values()) or
        set(sides.values())!={'first','second'} or not r['expected_pairs']):
        raise ValueError('nonempty cross-end plan and explicit end of every terminal are required')
    pairs=set(); used=set(); all_pairs={frozenset(x) for x in combinations(nodes,2)}
    for edge in r['expected_pairs']:
        if type(edge) is not list or len(edge)!=2:raise ValueError('invalid expected pair')
        key=frozenset(map(name,edge))
        if key not in all_pairs or key&used or sides[edge[0]]==sides[edge[1]]:raise ValueError('not an independent cross-end one-to-one harness')
        pairs.add(key);used.update(key)
    scanned={}
    for row in r['observations']:
        if type(row) is not list or len(row)!=4 or type(row[2]) is not bool:raise ValueError('invalid observation')
        key=frozenset(map(name,row[:2]));name(row[3])
        if key not in all_pairs or key in scanned:raise ValueError('invalid or duplicate observed pair')
        scanned[key]=row[2]
    if set(scanned)!=all_pairs:return respond(WAIT,'full scan table missing relations or NC positions')
    return respond(OK if all(observed==(key in pairs) for key,observed in scanned.items()) else BAD,'conductive topology only; ends of connected harness are excluded')


def n(x):
    try: return isinstance(x,(float,int)) and not isinstance(x,bool) and math.isfinite(x)
    except (OverflowError, ValueError): return False

def passive2(s, declared=None, real_normalized=None, tol=1e-9):
    if declared is not True or real_normalized is not True: return 'UNKNOWN'
    if not n(tol) or not 0<tol<1: return 'UNKNOWN'
    if not isinstance(s,(tuple,list)) or len(s)!=2 or any(not isinstance(r,(tuple,list)) or len(r)!=2 for r in s): return 'UNKNOWN'
    if any(not isinstance(v,(float,int,complex)) or isinstance(v,bool) or not n(v.real) or not n(v.imag) for r in s for v in r): return 'UNKNOWN'
    (a,b),(c,d)=s
    try:
        x=abs(a)**2+abs(c)**2
        y=abs(b)**2+abs(d)**2
        z=a.conjugate()*b+c.conjugate()*d
        lm=(x+y+math.hypot(x-y,2*abs(z)))/2
    except (OverflowError, ValueError): return 'UNKNOWN'
    if not math.isfinite(lm): return 'UNKNOWN'
    if lm>1+tol: return 'FAIL'
    if lm<1-tol: return 'PASS'
    return 'UNKNOWN'

def plane(intervals, verified_geometry=None, margin=0, heights=None):
    if verified_geometry is not True or not n(margin) or margin<0 or not isinstance(intervals,(tuple,list)) or not intervals: return 'UNKNOWN'
    if any(not isinstance(r,(tuple,list)) or len(r)!=2 or not all(n(x) for x in r) or r[0]>r[1] for r in intervals): return 'UNKNOWN'
    low=max(r[0] for r in intervals); high=min(r[1] for r in intervals)
    if high<low: return 'FAIL'
    if heights is None or not isinstance(heights,(tuple,list)) or not heights or not all(n(x) for x in heights): return 'UNKNOWN'
    possible=[x for x in heights if low<=x<=high]
    if not possible: return 'FAIL'
    if any(min(x-low,high-x)>margin for x in possible): return 'PASS'
    return 'UNKNOWN'


