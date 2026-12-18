"""比较供电脚与同网去耦电容的焊盘中心距。只读，输出 JSON。"""
import csv,json,math,argparse
from collections import defaultdict
from pathlib import Path
from geometry import length
from easyeda_native import split,native_id

def pads(path):
    # 统一为 PCB 平面上的 mil 坐标。底面镜像和多重焊盘需由设计软件导出。
    if path.suffix.lower()=='.csv':
        with path.open(encoding='utf-8-sig',newline='') as f:
            for r in csv.DictReader(f):
                unit=r['单位'].lower()
                scale={'mil':1,'mm':1/.0254}[unit]
                yield r['位号'],r['引脚'],r['网络'],r['层'],float(r['X'])*scale,float(r['Y'])*scale
        return
    if path.suffix.lower()!='.epcb2':raise ValueError('请指定 .epcb2 或焊盘表 CSV')
    docs=split(path)
    pcb,=[d for d in docs if d[0][1]['docType']=='PCB']
    library={d[0][1].get('uuid'):d for d in docs if d[0][1]['docType']=='FOOTPRINT'}
    attr=defaultdict(dict)
    nets={}
    for h,v in pcb:
        if h['type']=='ATTR':attr[v['parentId']][v['key']]=v.get('value')
        if h['type']=='PAD_NET':nets[tuple(native_id(h)[1:])]=v.get('padNet')
    for h,c in pcb:
        if h['type']!='COMPONENT':continue
        uid=h['id']
        ref=attr[uid].get('Designator')
        fp=attr[uid].get('Footprint')
        if not ref:continue
        if c['layerId']!=1 or fp not in library:
            yield ref,None,None,None,None,None
            continue
        angle=math.radians(c['angle'])
        co,si=math.cos(angle),math.sin(angle)
        for ph,v in library[fp]:
            if ph['type']!='PAD':continue
            pin=str(v['num'])
            net=nets.get((uid,v['num'],ph['id']))
            x,y=v['centerX'],v['centerY']
            layer={1:'顶层',2:'底层',12:'通孔'}.get(v['layerId'],'未知')
            yield ref,pin,net,layer,c['x']+co*x-si*y,c['y']+si*x+co*y

def check(path,chip,pin,ground,cap=None,limit=None,source=None):
    parts=defaultdict(dict)
    omitted=set()
    for ref,no,net,layer,x,y in pads(path):
        if ref!=chip and not (ref==cap if cap else ref.upper().startswith('C')):continue
        if not no or not layer or layer=='未知' or no in parts[ref]:
            omitted.add(ref)
            continue
        if not math.isfinite(x) or not math.isfinite(y):raise ValueError('坐标无效')
        parts[ref][no]=(net,layer,x,y)
    if chip in omitted or pin not in parts[chip] or ground not in parts[chip]:
        raise ValueError('引脚缺失、底面器件或焊盘重复。请用设计软件导出焊盘中心表')
    supply,ret=parts[chip][pin],parts[chip][ground]
    if not supply[0] or not ret[0] or supply[0]==ret[0]:raise ValueError('供电与返回网络须明确且不同')
    if limit and not (source or '').strip():raise ValueError('请给出中心距限值的依据')
    threshold=float(length(limit)) if limit else None
    options=[]
    for ref,p in parts.items():
        if ref==chip or ref in omitted:continue
        if len(p)!=2 or {v[0] for v in p.values()}!={supply[0],ret[0]}:
            if cap:omitted.add(ref)
            continue
        pos,neg=sorted(p,key=lambda k:p[k][0]!=supply[0])
        dist=math.dist(supply[2:],p[pos][2:])
        back=math.dist(ret[2:],p[neg][2:])
        verdict='待确认'
        if threshold is not None and cap and supply[1]==p[pos][1] and supply[1]!='通孔':
            verdict='通过' if dist<=threshold or math.isclose(dist,threshold,rel_tol=1e-12) else '不通过'
        options.append(dict(电容=ref,供电端=pos,返回端=neg,层=[supply[1],p[pos][1]],供电中心距mm=round(dist*.0254,9),返回中心距mm=round(back*.0254,9),供电距离判定=verdict))
    options.sort(key=lambda r:r['供电中心距mm'])
    status=options[0]['供电距离判定'] if options else '待确认'
    return dict(编号='PCB-067',检查项目='供电脚与电容焊盘中心距',器件=chip,供电脚=pin,返回脚=ground,供电网络=supply[0],返回网络=ret[0],上限=limit,依据=source,距离结果=status,匹配电容=options,未识别或不匹配=sorted(omitted),建议={'待确认':'确认电容用途、引脚和距离要求。','不通过':'缩短供电脚与电容的距离，重新核对回流路径。','通过':'继续检查实际走线、回流与电容工作频带。'}[status])

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('board',type=Path)
    for key in ['chip','pin','ground','cap','limit','source']:
        p.add_argument('--'+key,required=key in ('chip','pin','ground'))
    args=vars(p.parse_args())
    try:print(json.dumps(check(args.pop('board'),**args),ensure_ascii=False,indent=2))
    except (ValueError,TypeError,LookupError,OSError,ArithmeticError) as e:p.error(str(e))

