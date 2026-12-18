"""离线 PCB 审查。运行 python review.py --help 查看参数。"""
import sys
sys.dont_write_bytecode=True
import argparse,csv,json,hashlib
from collections import Counter
from pathlib import Path
from decimal import Decimal
import geometry as geo
import measure as m

HERE=Path(__file__).resolve().parent
RULES=json.loads((HERE.parent/'references/rules.json').read_text('utf-8-sig'))
INDEX={x['编号']:x for x in RULES}
PASS,FAIL,WAIT,NA,TRADE='通过','不通过','待确认','不适用','待取舍'
STATES=[PASS,FAIL,WAIT,NA,TRADE]
METRICS={24:'mil',26:'mV',27:'W',30:'K',59:'mil',84:'处',93:'dB',110:'ps',114:'mil',118:'Ω',141:'%',143:'%',173:'%',178:'mV',179:'μs',186:'K',187:'K'}
MINIMUM={24,93,173,186,187}
def number(i):return f'PCB-{i:03}'
def getjson(path):
    return json.loads(path.read_text('utf-8-sig'))
def text(v):
    return str(v or '').strip()

def extra(board,limit):
    import copper_geometry as cg
    from easyeda_native import split
    docs=split(board)
    pcb=next(doc for doc in docs if doc[0][1]['docType']=='PCB')
    if {v['layerId'] for h,v in pcb if h['type']=='LAYER' and v.get('use') and (v.get('layerType') in ('SIGNAL','PLANE','TOP','BOTTOM') or v.get('layerId') in (1,2))} not in ({1,2},{1,2,15,16}):
        raise ValueError('扩展检查仅支持双层和四层板')
    cu=cg.read_board(board,docs)[6]
    for l,objects in cu.items():
        shapes=[s for s in objects if s[1] and not s[2].is_empty]
        tree=cg.STRtree([s[2] for s in shapes])
        for i,(kind,net,g,label) in enumerate(shapes):
            a,b,c,d=g.bounds
            margin=limit*.0254+.00005
            for j in tree.query(cg.box(a-margin,b-margin,c+margin,d+margin)):
                if i>=j:continue
                k,name,geom,tag=shapes[j]
                if name==net or {kind,k}<={'line','via'}:continue
                gap=g.distance(geom)/.0254
                if gap<=limit+.00005/.0254:
                    yield (str(l),net+' / '+name,str(label)+' / '+str(tag),gap,WAIT)

def geometry(board,raw,width,gap,extended):
    widths,items,skipped=geo.read(board,raw)
    details=[]
    results={}
    if widths:
        smallest,layer,net,label=min(widths)
        desc=f'{len(widths)} 段，最窄 {geo.show(smallest)}，{layer}，{net}，{label}'
        narrow=[x for x in widths if x[0]<width]
        for w,l,n,z in narrow:
            details.append([number(10),FAIL,l,n,z,geo.show(w),geo.show(width)])
        incomplete='无网络图形' in skipped or '圆弧' in skipped or '其他铜图形' in skipped
        if incomplete:desc+='。另查未覆盖的铜图形'
        results[10]=(FAIL if narrow else WAIT if incomplete else PASS,geo.show(width),desc+f'。低于下限 {len(narrow)} 段','加宽标出的线段，检查焊盘出口和相邻铜距。' if narrow else '核对未识别图形。' if incomplete else '')
    else:results[10]=(WAIT,geo.show(width),'未找到有网络的直线走线','检查铜层、网络和导出内容。')
    pairs=list(geo.gaps(items,float(gap)))
    msg='已查同层异网直线和普通通孔'
    if board.suffix.lower()=='.csv':msg='仅检查表内直线，另查未导出的铜图形'
    if extended:
        if board.suffix.lower()!='.epcb2':raise ValueError('--extended requires EasyEDA Pro .epcb2')
        try:
            more=list(extra(board,float(gap)))
        except ImportError as e:
            raise ValueError('扩展检查需要 Shapely 2.x，见使用说明') from e
        except (ValueError,KeyError,TypeError,IndexError,StopIteration,AttributeError) as e:
            msg+=f'。扩展图形解析失败，需复核（{e}）'
            skipped.add('扩展图形')
        else:
            msg+=f'。扩展检查另发现 {len(more)} 对需复核。请核对焊盘方向、特殊形状和铺铜边界'
            pairs.extend(more)
    if skipped:msg+='。基础检查未覆盖'+'、'.join(sorted(skipped))
    if not any(len({x[3] for x in group})>1 for group in items.values()):
        skipped.add('无可比较的异网图形')
        msg+='。无可比较的异网走线或通孔'
    for l,n,z,g,state in pairs:details.append([number(9),state,l,n,z,geo.show(g),geo.show(gap)])
    bad=sum(p[-1]==FAIL for p in pairs)
    state=FAIL if bad else WAIT if skipped or pairs else PASS
    results[9]=(state,geo.show(gap),msg+f'。确认不足 {bad} 对，待复核 {len(pairs)-bad} 对','按明细拉开异网铜边，复查改线后的间距。' if bad else '用完整铜层和设计规则检查报告复核。' if state==WAIT else '')
    return results,details

def measured(config):
    results={}
    for key,entry in config.get('测量',{}).items():
        if key not in INDEX:raise ValueError('未知编号 '+key)
        i=int(key[-3:])
        if i not in METRICS:raise ValueError('不支持该项数值比较 '+key)
        source=m.name(entry['依据'])
        unit=entry['单位']
        if unit!=METRICS[i] and not (METRICS[i]=='mil' and unit=='mm'):raise ValueError(key+' 应使用 '+METRICS[i])
        lo,hi=m.interval(entry['范围'],i not in (93,186,187))
        limit=m.num(entry['限值'])
        if i in (84,118) and limit!=0:raise ValueError(key+' 超限量或断点上限为 0')
        if i==84 and any(x%1 for x in (lo,hi)):raise ValueError('断点数须为整数')
        if i==173 and (limit<0 or limit>100 or hi>100):raise ValueError('效率应在 0 至 100% 内')
        if i not in (93,186,187) and (limit<0 or METRICS[i]=='mil' and limit==0):raise ValueError('请核对限值 '+key)
        lower=i in MINIMUM
        state=PASS if (lo>=limit if lower else hi<=limit) else FAIL if (hi<limit if lower else lo>limit) else WAIT
        fmt=lambda x:geo.show(x if unit=='mil' else x/Decimal('.0254')) if unit in ('mm','mil') else f'{x} {unit}'
        results[i]=(state,('≥ ' if lower else '≤ ')+fmt(limit),fmt(lo)+' 至 '+fmt(hi)+'，'+source,'缩小测量误差，重新比较。' if state==WAIT else '')
    for key,r in config.get('专项',{}).items():
        if key not in INDEX:raise ValueError('未知编号 '+key)
        i=int(key[-3:])
        source=m.name(r['依据'])
        note=''
        if i in (20,34,181):
            ans={20:m.harness,34:m.capacity,181:m.cut}[i](r)
            state={m.OK:PASS,m.BAD:FAIL,m.WAIT:WAIT}[ans['status']]
            if i==181 and state==PASS:note='。直流功率范围 '+' 至 '.join(ans['power_W'])+' W'
        elif i==129:
            s=[[complex(v) if type(v)==str else v for v in row] for row in r['矩阵']]
            state={'PASS':PASS,'FAIL':FAIL,'UNKNOWN':WAIT}[m.passive2(s,r['预期无源'],r['实阻抗功率归一'],r['误差'])]
            note='。仅限所列频点'
        elif i==196:
            state={'PASS':PASS,'FAIL':FAIL,'UNKNOWN':WAIT}[m.plane(r['允许区间'],r['已核对公差'],r['余量'],r['可选高度'])]
            note='。仅检查共同安装高度'
        else:raise ValueError('不支持的专项 '+key)
        results[i]=(state,'见专项输入',source+note,'')
    return results

def writecsv(path,head,rows):
    with path.open('x',encoding='utf-8-sig',newline='') as f:
        w=csv.writer(f)
        w.writerow(head)
        for row in rows:
            w.writerow(["'"+s if s.lstrip().startswith(('=','+','-','@')) else s for s in map(str,row)])

def review(board,config,manual,width,gap,extended):
    raw=board.read_bytes()
    sha=hashlib.sha256(raw).hexdigest()
    results,details=geometry(board,raw.decode('utf-8-sig'),width,gap,extended)
    if hashlib.sha256(board.read_bytes()).hexdigest()!=sha:raise ValueError('板文件发生变化，请使用稳定副本')
    results.update(measured(config))
    rows=[]
    for rule in RULES:
        code=rule['编号']
        i=int(code[-3:])
        state,limit,note,tip=results.get(i,(WAIT,'','',''))
        origin='自动' if i in results else '未填写'
        if i in (9,10):limit='≥ '+limit
        if code in manual:
            r=manual[code]
            decision=text(r['结果'])
            why=text(r['检查记录'])
            if decision not in STATES or not why:raise ValueError(code+' 需填写有效结果和检查记录')
            if decision==TRADE and i in {9,10,23,24,42,131,157}:raise ValueError(code+' 属于明确约束，按原限值判定')
            if decision==TRADE and not text(r['要求']):raise ValueError(code+' 请写明需要权衡的目标')
            note=(note+'。' if note else '')+'人工记录：'+why
            if i in results and (state==FAIL or decision==NA or state==WAIT and decision in (PASS,TRADE)):
                note+='。人工意见为'+decision+'，保留自动结果'
            else:
                state=decision
                origin='人工复核' if i in results else '人工'
                tip=''
            if text(r['要求']):limit+=' '+text(r['要求'])
        if state==TRADE:tip='比较备选方案，记录对两项目标的影响和最终选择。'+rule['检查方法']
        elif state in (WAIT,FAIL) and not tip:
            tip=rule['检查方法']
            if state==FAIL:
                tip={173:'分列导通、开关和辅助供电损耗，先处理最大损耗项，再按相同负载复测。',26:'沿供电和返回路径分段测压降，优先处理压降最大的连接点或窄铜段。',30:'定位热点，复查分流、铜截面和散热条件。',196:'调整垫片厚度或安装高度，再检查各处间隙是否同时合格。'}.get(i,tip)
        if state in (PASS,NA):tip=''
        limit=limit.strip()
        if origin=='未填写':state='未检查'
        rows.append([code,rule['类别'],rule['检查项目'],state,origin,limit,note,tip,results.get(i,('',))[0]])
    counts=Counter(x[3] for x in rows)
    auto=Counter(v[0] for v in results.values())
    return board.name,sha,rows,details,counts,auto

def report(folder,res,source):
    name,sha,rows,details,counts,auto=res
    folder.mkdir(parents=True,exist_ok=False)
    headers='编号 类别 检查项目 结果 判断方式 要求 检查记录 建议 自动原判'.split()
    cols='编号 结果 层 网络 对象 实际值 下限'.split()
    writecsv(folder/'审查表.csv',headers,rows)
    writecsv(folder/'问题明细.csv',cols,details)
    data=dict(板文件=name,文件校验值=sha,限值依据=source,统计={s:counts[s] for s in STATES+['未检查']},自动检查={s:auto[s] for s in STATES[:3]},问题位置数=len(details))
    print(json.dumps(data,ensure_ascii=False))
def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('board',type=Path,help='KiCad .kicad_pcb / EasyEDA Pro .epcb2 / .eprj3 / CSV')
    p.add_argument('--width',required=True,help='最小线宽，如 6mil')
    p.add_argument('--gap',required=True,help='最小异网间距，如 0.15mm')
    p.add_argument('--source',required=True,help='限值依据')
    p.add_argument('--out',required=True,type=Path,help='新报告目录')
    p.add_argument('--data',type=Path,help='可选，测量与专项数据 JSON')
    p.add_argument('--manual',type=Path,help='可选，已填写的审查清单 CSV')
    p.add_argument('--extended',action='store_true',help='增加焊盘与铺铜筛查，需 Shapely 2.x')
    a=p.parse_args()
    try:
        width,gap=geo.length(a.width),geo.length(a.gap)
        if not a.source.strip():raise ValueError('请填写限值依据')
        boards=geo.boards(a.board.resolve())
        if a.out.exists():raise ValueError('报告目录已存在，请指定新目录')
        if len(boards)>1 and (a.manual or a.data):raise ValueError('测量和人工记录须逐板提供，请指定单个板文件')
        cfg=getjson(a.data) if a.data else {}
        if not isinstance(cfg,dict) or set(cfg)-{'测量','专项'}:raise ValueError('数据应只包含测量或专项')
        manual={}
        if a.manual:
            with a.manual.open(encoding='utf-8-sig',newline='') as f:
                reader=csv.DictReader(f)
                if not {'编号','检查项目','结果','检查记录','要求'}<=set(reader.fieldnames or []):raise ValueError('请检查人工表的列名')
                for r in reader:
                    if not text(r['结果']):continue
                    key=r['编号']
                    if key in manual or key not in INDEX or r['检查项目']!=INDEX[key]['检查项目']:raise ValueError('重复或不匹配的规则 '+key)
                    manual[key]=r
        reports=[review(b,cfg,manual,width,gap,a.extended) for b in boards]
        for b,r in zip(boards,reports):report(a.out/b.stem if len(boards)>1 else a.out,r,a.source)
        if len(boards)>1:
            writecsv(a.out/'各板汇总.csv',['板文件',*STATES,'未检查','自动检查项数'],[[r[0],*[r[4][s] for s in STATES+['未检查']],sum(r[5].values())] for r in reports])
    except (ValueError,OSError,LookupError,TypeError,ArithmeticError,AttributeError,csv.Error) as e:
        p.error('检查输入和文件格式：'+str(e))
if __name__=='__main__':main()
