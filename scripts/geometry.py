"""只读 PCB 走线检查。内部长度采用 mil。"""
import csv, json, math, re
from pathlib import Path
from decimal import Decimal
from collections import defaultdict

def length(text):
    m=re.fullmatch(r'\s*(\d+(?:\.\d*)?|\.\d+)\s*(mm|mil)\s*',str(text),re.I)
    if not m: raise ValueError('长度要带单位，例如 6mil 或 0.1524mm')
    x=Decimal(m[1])
    if m[2].lower()=='mm': x/=Decimal('0.0254')
    if not 0<float(x)<1e9: raise ValueError('尺寸超出范围')
    return x

def show(x):
    return f'{float(x):.9g} mil / {float(x)*.0254:.9g} mm'

def boards(path):
    if path.is_dir():
        found=list(path.glob('*.eprj3'))
        if len(found)!=1: raise ValueError('目录中应有一个 .eprj3 文件，或直接指定 .epcb2')
        path=found[0]
    if path.suffix.lower() in ('.epcb2','.csv','.kicad_pcb'): return [path]
    if path.suffix.lower()!='.eprj3': raise ValueError('请选择 .kicad_pcb、.epcb2、.eprj3 或走线 CSV')
    q=json.loads(path.read_text('utf-8-sig'))['profile']
    folder=(path.parent/'pcb').resolve()
    files=[]
    for m in q['pcbs'].values():
        if m.get('parent_uuid'):continue
        f=(folder/(m['title']+'.epcb2')).resolve()
        if f.parent!=folder or not f.is_file():raise ValueError('工程中的板文件缺失或路径无效')
        files.append(f)
    if not files or len(files)!=len(set(files)):raise ValueError('工程没有独立板文件或文件重复')
    return files

def read(path,raw):
    items=defaultdict(list)
    widths=[]
    skipped=set()
    def add(layer,net,label,x,y,u,v,w,trace=True):
        pts=tuple(map(float,(x,y,u,v)))
        if not all(math.isfinite(a) for a in pts) or not 0<float(w)<1e9:raise ValueError('无效的坐标或宽度')
        if not net or not str(net).strip():
            skipped.add('无网络图形')
            return
        if trace:widths.append((w,layer,net,label))
        items[layer].append((pts[:2],pts[2:],float(w)/2,net,label))
    if path.suffix.lower()=='.csv':
        for i,r in enumerate(csv.DictReader(raw.splitlines()),2):
            unit=r['单位'].strip().lower()
            if unit not in ('mil','mm') or not r['层'].strip() or not r['网络'].strip():raise ValueError(f'第{i}行缺少层、网络或单位')
            scale=Decimal(1) if unit=='mil' else Decimal('.0254')
            add(r['层'],r['网络'],f'第{i}行',*(Decimal(r[k])/scale for k in ('X1','Y1','X2','Y2')),length(r['线宽']+unit))
        if not widths:raise ValueError('走线表为空')
        return widths,items,skipped
    if path.suffix.lower()=='.kicad_pcb':
        from kicad import read_board
        read_board(raw,add,skipped)
        return widths,items,skipped
    active=False
    docs=0
    records=[]
    layers={}
    for line in raw.splitlines():
        if not line.strip():continue
        h,sep,v=line.partition('||')
        if not sep:raise ValueError('无法识别板文件记录')
        h=json.loads(h)
        t=h['type']
        if t=='DOCHEAD':
            active=json.loads(v.rstrip('|'))['docType']=='PCB'
            docs+=int(active)
        if not active:continue
        val=json.loads(v.rstrip('|') or '{}',parse_float=Decimal)
        if not val:continue
        if t=='LAYER' and val.get('use') and (val['layerType'] in ('TOP','BOTTOM','SIGNAL','PLANE') or val['layerId'] in (1,2) or 15<=val['layerId']<=46):
            layers[val['layerId']]=val['layerName']
        if t in ('LINE','VIA','ARC','COMPONENT','PAD','FILL','POUR','POURED','POLY','STRING','REGION'):
            records.append((t,h.get('id',''),val))
    if docs!=1 or not {1,2}<=layers.keys() or len(set(layers.values()))!=len(layers):raise ValueError('需要单个 PCB 文档及可识别的独立铜层')
    for t,label,v in records:
        l=v.get('layerId')
        net=v.get('netName')
        if t=='VIA':
            if v.get('viaType','NORMAL')!='NORMAL':
                skipped.add('盲埋孔')
                continue
            for k,name in layers.items():
                if k not in (v.get('unusedInnerLayers') or []):
                    add(name,net,label,v['centerX'],v['centerY'],v['centerX'],v['centerY'],v['viaDiameter'],False)
        elif t=='LINE' and l in layers:
            add(layers[l],net,label,v['startX'],v['startY'],v['endX'],v['endY'],v['width'])
        elif t in ('COMPONENT','PAD'):skipped.add('焊盘')
        elif l in layers or t=='POURED':
            skipped.add({'ARC':'圆弧','FILL':'填充','POUR':'铺铜','POURED':'铺铜','STRING':'铜层文字'}.get(t,'其他铜图形'))
    return widths,items,skipped

def distance(a,b,c,d):
    def cross(p,q,r):
        return (q[0]-p[0])*(r[1]-p[1])-(q[1]-p[1])*(r[0]-p[0])
    def point(p,q,r):
        x,y=q[0]-p[0],q[1]-p[1]
        u,v=r[0]-p[0],r[1]-p[1]
        t=max(0,min(1,(x*u+y*v)/(x*x+y*y))) if x or y else 0
        return math.hypot(u-t*x,v-t*y)
    if cross(a,b,c)*cross(a,b,d)<0 and cross(c,d,a)*cross(c,d,b)<0:return 0.
    return min(point(a,b,c),point(a,b,d),point(c,d,a),point(c,d,b))

def gaps(items,limit):
    # 按左边界排序，只检查水平和垂直间距可能不足的图形。
    for layer,shapes in items.items():
        active=[]
        for a,b,r,net,label in sorted(shapes,key=lambda p:min(p[0][0],p[1][0])-p[2]):
            left=min(a[0],b[0])-r-limit-1e-8
            active=[s for s in active if s[0]>=left]
            for _,c,d,t,other,tag in active:
                if net==other:continue
                if max(min(a[1],b[1])-max(c[1],d[1]),min(c[1],d[1])-max(a[1],b[1]))>limit+r+t+1e-8:continue
                gap=max(0.,distance(a,b,c,d)-r-t)
                if gap<limit:
                    yield layer,net+' / '+other,label+' / '+tag,gap,('不通过' if gap<limit-1e-8 else '待确认')
            active.append((max(a[0],b[0])+r,a,b,r,net,label))

