"""Extract layout facts before placement, routing and handoff. No project writes."""
import argparse, json, math, re, hashlib, fnmatch
from collections import defaultdict, Counter
from pathlib import Path
from decimal import Decimal
import geometry as geo

ROOT = Path(__file__).resolve().parent.parent
RULES = json.loads((ROOT/'references/rules.json').read_text('utf-8-sig'))
LATER = {11,12,13,15,17,19,20,30,91,92,93,129,143,160,168,169,172,173,174,175,176,177,178,179,180,181,182,187,194}
STAGES = {
    '布局': {1,2,4,5,6,7,8,14,16,18,35,36,37,38,39,40,41,43,44,45,46,47,48,49,50,51,52,54,55,60,62,64,65,66,67,68,69,70,72,73,74,76,77,78,79,94,97,99,100,101,103,104,109,117,128,131,132,133,134,135,136,146,147,148,155,156,157,158,159,161,162,163,164,165,166,167,170,171,183,184,185,186,188,189,190,191,192,193,195,196},
    '交付或测试': LATER
}

def plan():
    for i,r in enumerate(RULES,1):
        stage=next((s for s,ids in STAGES.items() if i in ids),'布线')
        yield [r['编号'],stage,r['检查项目'],r['检查方法']]

def finish(path):
    decisions=json.loads(path.read_text('utf-8-sig'))
    if not isinstance(decisions,list):raise ValueError('Expected an array of decisions')
    seen=set()
    counts=Counter()
    blockers=[]
    for row in decisions:
        if not isinstance(row,list) or len(row)!=3:raise ValueError('Expected [id, decision, basis]')
        code,state,reason=row
        if code in seen or not str(reason).strip() or not isinstance(reason,str):
            raise ValueError('Duplicate rule or missing basis: '+code)
        seen.add(code)
        if state not in ('满足','需修改','不适用','待取舍','缺设计输入','后续验证'):
            raise ValueError('Unknown decision: '+state)
        if state=='后续验证' and int(code.split('-')[1]) not in LATER:
            raise ValueError('Address the layout obligation now: '+code)
        counts[state]+=1
        if state in ('需修改','待取舍','缺设计输入'):blockers.append(code)
    expected={r['编号'] for r in RULES}
    if seen!=expected:raise ValueError('Missing or unexpected IDs: '+str(sorted(expected^seen)))
    print(json.dumps(dict(分类=counts,未解决=blockers),ensure_ascii=False))
    return bool(blockers)

def extract(path):
    raw=path.read_bytes()
    text=raw.decode('utf-8-sig')
    widths,items,skipped=geo.read(path,text)
    facts=dict(board=path.name,sha256=hashlib.sha256(raw).hexdigest(),units='mm',excluded=sorted(skipped))
    rules={}
    classes={}
    named={}
    assignments={}
    def mm(x):return float(x)*.0254
    if path.suffix.lower()=='.epcb2':
        import easyeda_native as ea
        docs=ea.split(path)
        pcb,=[d for d in docs if d[0][1]['docType']=='PCB']
        names={v['layerId']:v['layerName'] for h,v in pcb if h['type']=='LAYER' and v.get('use')}
        for h,v in pcb:
            if h['type']=='RULE':
                key=ea.native_id(h)
                if len(key)>2:named[key[1],key[2]]=v['ruleContext']
                if v.get('ruleState')=='DEFAULT':rules[key[1]]=v['ruleContext']
            if h['type']=='LINE' and v.get('ruleName'):
                assignments[h['id']]=v['ruleName']
            if h['type']=='NET' and any(v.get(k) for k in ('netClass','ruleName','differentialName')):
                classes[ea.native_id(h)[1]]=v
        facts['net_settings']=classes
        facts['object_rule_names']=assignments
        facts['named_rules_mil']={k+':'+name:value for (k,name),value in named.items() if k in ('TRACK','SAFE')}
        facts['native_rules_mil']={k:rules[k] for k in ('SAFE','TRACK','RADIUS','OTHER') if k in rules}
        track=rules.get('TRACK',{}).get('track',{})
        widths_by_layer={names.get(r['layerId']):mm(r['stroMin']) for r in track.get('content',[]) if track.get('isOpen')}
        facts['width_scope']='single default used for screening' if len(widths_by_layer)==1 else 'by layer'
        safe=rules.get('SAFE',{})
        matrices={names.get(r['layerId']):r['content'] for r in safe.get('safeSpacing',[]) if r.get('isOpen')}
        def resolve(layer,net):
            w=widths_by_layer.get(layer)
            mat=matrices.get(layer)
            if len(widths_by_layer)==1 and rules['TRACK'].get('isForAll','ALL')=='ALL':w=next(iter(widths_by_layer.values()))
            if safe.get('isForAll')=='ALL' and matrices:mat=next(iter(matrices.values()))
            spec=classes.get(net,{}).get('ruleName')
            if isinstance(spec,str) and ('SAFE',spec) in named:
                cfg=named['SAFE',spec]
                mat=next((r['content'] for r in cfg.get('safeSpacing',[]) if r.get('isOpen') and (cfg.get('isForAll')=='ALL' or names.get(r['layerId'])==layer)),None)
            return w,mm(mat[0][0]) if mat else None
        facts['copper_layers']={v['layerId']:v['layerName'] for h,v in pcb if h['type']=='LAYER' and v.get('use') and v['layerType'] in ('TOP','BOTTOM','SIGNAL','PLANE')}
        try:
            import features
        except ModuleNotFoundError as e:
            if e.name not in ('shapely','shapely.lib'):raise
            facts['extended']='Shapely unavailable. Inspect placement and return paths using CAD data.'
        else:
            if set(facts['copper_layers']) in ({1,2},{1,2,15,16}):
                facts['extended']=features.analyze(path,docs)
            else:facts['extended']='Unsupported copper stack. Check native geometry.'
    elif path.suffix.lower()=='.kicad_pcb':
        pro=path.with_suffix('.kicad_pro')
        cfg=json.loads(pro.read_text('utf-8-sig')) if pro.exists() else {}
        defaults=cfg.get('board',{}).get('design_settings',{}).get('rules',{})
        nets=cfg.get('net_settings',{})
        facts['project_rules_mm']=defaults
        facts['net_settings']=nets
        facts['custom_rules_present']=path.with_suffix('.kicad_dru').is_file()
        def resolve(layer,net):
            # Preferred netclass width is not a minimum.
            cls=next((r['netclass'] for r in nets.get('netclass_patterns',[]) if fnmatch.fnmatchcase(net,r['pattern'])),'Default')
            gap=next((r.get('clearance',0) for r in nets.get('classes',[]) if r['name']==cls),0)
            return defaults.get('min_track_width'),max(defaults.get('min_clearance',0),gap or 0)
    else:
        def resolve(layer,net):return None,None
    summary={}
    violations=[]
    for layer,group in items.items():
        for a,b,r,n,z in group:
            w,g=resolve(layer,n)
            spec=assignments.get(z) or classes.get(n,{}).get('ruleName')
            if spec:
                override=named.get(('TRACK',str(spec)),{})
                tr=override.get('track',{})
                rr=tr.get('content',[])
                w=next((mm(r['stroMin']) for r in rr if tr.get('isOpen') and (len(rr)==1 or names.get(r['layerId'])==layer)),None)
            row=summary.setdefault((layer,n),dict(layer=layer,net=n,length=0,segments=0,min_width=None,width_limit=w,trace_gap=g))
            if a==b:continue
            if spec:row.setdefault('overrides',{})[z]=w
            width=mm(2*r)
            row['length']+=mm(math.dist(a,b))
            row['segments']+=1
            row['min_width']=min(row['min_width'] or width,width)
            if w and width<w-1e-9:violations.append([layer,n,z,width,w])
    facts['coverage']={'width_missing':[list(k) for k,v in summary.items() if v['segments'] and (not v['width_limit'] or None in v.get('overrides',{}).values())],
                       'gap_missing':[list(k) for k,v in summary.items() if v['segments'] and not v['trace_gap']]}
    facts['net_names']=sorted({r['net'] for r in summary.values()})
    facts['nets']=list(summary.values())
    facts['trace_width_below_default']=violations
    # Apply trace-to-trace spacing only to traces. Preserve other matrix cells for CAD verification.
    traces={l:[p for p in group if p[0]!=p[1]] for l,group in items.items()}
    largest=max((r['trace_gap'] or 0 for r in summary.values()),default=0)
    gaps=[]
    if largest:
        for layer,pair,z,g,status in geo.gaps(traces,largest/.0254):
            ns=pair.split(' / ')
            if len(ns)!=2:continue
            limit=max(resolve(layer,n)[1] or 0 for n in ns)
            if mm(g)<limit-1e-9:gaps.append([layer,pair,z,mm(g),limit])
    facts['trace_gap_below_default']=gaps if largest else None
    facts['min_trace_mm']=mm(min(w[0] for w in widths)) if widths else None
    facts['trace_count']=len(widths)
    if path.read_bytes()!=raw:raise ValueError('Board changed during read')
    return facts

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('board',nargs='?',type=Path)
    p.add_argument('--out',type=Path)
    p.add_argument('--finish',type=Path)
    p.add_argument('--loads',type=Path,help='AI-extracted, per-segment currents and finished plating')
    a=p.parse_args()
    if a.finish:raise SystemExit(2 if finish(a.finish) else 0)
    if not a.board:
        for row in plan():print(*row,sep='\t')
    else:
        if not a.out:p.error('Provide --out for a new evidence directory')
        files=geo.boards(a.board)
        a.out.mkdir(parents=True)
        for f in files:
            facts=extract(f)
            if a.loads:
                cfg=json.loads(a.loads.read_text('utf-8-sig'))[f.name]
                ext=facts['extended']
                loss={}
                for tag,n,l,w,length,area,factor in ext['segments']:
                    if tag not in cfg.get('segments',{}):continue
                    item=cfg['segments'][tag]
                    source=item['source'].strip()
                    vals=[float(item[k]) for k in ('A','rms_A','rho_ohm_mm')]
                    if not source or not all(math.isfinite(v) for v in vals) or vals[1]<abs(vals[0]) or vals[2]<=0:
                        raise ValueError('Check segment current, resistivity and source')
                    if factor:
                        R=factor*vals[2]
                        loss[tag]=dict(ohm=R,V=vals[0]*R,W=vals[1]**2*R,source=source)
                facts['segment_loss']=loss
                if set(loss)!=set(cfg.get('segments',{})):raise ValueError('Missing segment or thickness')
                if 'plating_mm' in cfg:
                    t=float(cfg['plating_mm'])
                    if not 0<t<1 or not cfg['source'].strip() or cfg['diameter']!='finished':raise ValueError('Check plating data')
                    facts['via_wall_mm2']={r[0]:math.pi*t*(r[3]+t) for r in ext['vias']}
            (a.out/(f.name+'.json')).write_text(json.dumps(facts,ensure_ascii=False,indent=1),'utf8')
            print(json.dumps(dict(board=f.name,segments=facts['trace_count'],min_mm=facts['min_trace_mm'],width_flags=len(facts['trace_width_below_default']),gap_flags=len(facts['trace_gap_below_default'] or []),missing_limits={k:len(v) for k,v in facts['coverage'].items()})))
