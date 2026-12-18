"""Geometry evidence for layout decisions. Positions and distances in mm."""
import re, math, heapq
from collections import defaultdict, Counter
import shapely as sh
from copper_geometry import read_board, coords, idx, M

def analyze(path,docs):
    p,_,pads,holes,vias,tracks,cu,pours=read_board(path,docs)
    layers=sorted(cu,key=lambda x:({1:0,2:100}.get(x,x)))
    thickness={idx(h)[1]:v['thickness']*M for h,v in p['LAYER_PHYS'] if idx(h)[1] in layers}
    board=[sh.LineString(coords(v['path'],M)) for h,v in p['POLY'] if v['layerId']==11]
    edge=sh.union_all(board) if board else None
    bynet=defaultdict(list)
    comp=defaultdict(dict)
    for pin,r in pads.items():
        if '.' not in pin or not r['net']:continue
        ref=pin.rsplit('.',1)[0]
        comp[ref][pin]=r['net']
        bynet[r['net']].append(pin)
    def pos(pin):return pads[pin]['center']
    def dist(a,b):return math.dist(pos(a),pos(b))
    def closest(pin,options):return min(options,key=lambda x:dist(pin,x))
    # Build a centerline graph. No inferred connection across planes or missing junctions.
    graph=defaultdict(list)
    nets=defaultdict(list)
    nodes=defaultdict(list)
    def link(a,b,length):
        graph[a].append((b,length))
        graph[b].append((a,length))
    def node(n,l,xy):return n,l,*[round(v,6) for v in xy]
    segments=[]
    via_counts=Counter(v[0] for v in vias)
    for n,l,w,line,z in tracks:
        a,b=[node(n,l,xy) for xy in line.coords]
        link(a,b,line.length)
        nets[n].append((l,line,w))
        t=thickness.get(l)
        segments.append([z,n,l,w,line.length,w*t if t else None,line.length/(w*t) if t else None])
    for n,pt,diam,hole,z in vias:
        span=[node(n,l,pt.coords[0]) for l in layers if node(n,l,pt.coords[0]) in graph]
        for x,y in zip(span,span[1:]):link(x,y,0)
    for a in graph:nodes[a[0]].append(a)
    pins={}
    for pin,r in pads.items():
        pins[pin]=[a for a in nodes[r['net']] if a[1] in r['layers'] and r['ob'].covers(sh.Point(a[2:]))]
    def route(x,y):
        queue=[(0,0,k) for k in pins[x]]
        heapq.heapify(queue)
        done=set()
        while queue:
            d,changes,k=heapq.heappop(queue)
            if k in done:continue
            if k in pins[y]:return round(d,6),changes
            done.add(k)
            for b,t in graph[k]:
                if b not in done:heapq.heappush(queue,(d+t,changes+int(k[1]!=b[1]),b))
        return None,None
    def ground(n):return bool(re.search(r'GND|VSS|(^|_)RET($|_)|^0$',n,re.I))
    def pair(a,b):return [a,b,dist(a,b),*route(a,b)]
    caps=[r for r in comp if r.startswith('C') and len(comp[r])==2]
    dec=[]; gates=[];kelvin=[];loops=[]
    for r,pinmap in comp.items():
        returns=[x for x,n in pinmap.items() if ground(n)]
        if r.startswith('U') and returns:
            for x,n in pinmap.items():
                if ground(n):continue
                options=[k for c in caps for k,m in comp[c].items() if m==n and set(comp[c].values())&{pinmap[g] for g in returns}]
                if options:
                    y=closest(x,options)
                    b=next(k for k in comp[y.rsplit('.',1)[0]] if k!=y)
                    a=closest(b,[g for g in returns if pinmap[g]==pads[b]['net']])
                    dec.append([pair(x,y),pair(a,b)])
        if r.startswith('Q'):
            for x,n in pinmap.items():
                for y in bynet[n]:
                    if not y.startswith('R') or not re.search('GATE|^G[HL0-9_]|^RG',n+' '+y,re.I):continue
                    resistor=y.rsplit('.',1)[0]
                    others=[k for k in comp[resistor] if k!=y]
                    if not others:continue
                    z=others[0]
                    if pads[z]['net'] in pinmap.values() or ground(pads[z]['net']):continue
                    drivers=[k for k in bynet[pads[z]['net']] if k.startswith(('U','Q')) and not k.startswith(r+'.')]
                    if drivers:
                        driver=closest(z,drivers)
                        gates.append([pair(x,y),pair(z,driver),dist(x,driver)])
        if re.match(r'^(RS|SHUNT)',r):
            for x,n in pinmap.items():
                taps=[k for k in bynet[n] if k.startswith(('R','U')) and not k.startswith(r+'.')]
                if taps:
                    y=closest(x,taps)
                    kelvin.append([pair(x,y),[(a[1],a[2:],len(graph[a])) for a in pins[x]]])
    for n,group in bynet.items():
        if not re.match('^(SW|PHASE|LX)',n,re.I):continue
        switches={k.rsplit('.',1)[0] for k in group if k.startswith('Q')}
        for high in sorted(switches):
            for low in sorted(switches-{high}):
                for rail in set(comp[high].values())-{n}:
                    for ret in filter(ground,set(comp[low].values())):
                        choices=[c for c in caps if set(comp[c].values())=={rail,ret}]
                        if not choices:continue
                        pin=lambda ref,net:next(k for k,m in comp[ref].items() if m==net)
                        cap=min(choices,key=lambda c:dist(pin(c,rail),pin(high,rail))+dist(pin(c,ret),pin(low,ret)))
                        ring=[pin(cap,rail),pin(high,rail),pin(high,n),pin(low,n),pin(low,ret),pin(cap,ret)]
                        hull=sh.MultiPoint([pos(k) for k in ring]).convex_hull
                        loops.append([n,ring,hull.area,[pair(ring[i],ring[i+1]) for i in (0,2,4)]])
    pairs=[]
    for n in nets:
        other=re.sub(r'P(\d*)$',r'N\1',n)
        if other==n or other not in nets:continue
        a,b=nets[n],nets[other]
        lengths=[sum(g.length for l,g,w in group) for group in (a,b)]
        gaps=[g.distance(h)-(w+v)/2 for l,g,w in a for m,h,v in b if l==m]
        paths=[]
        for net in (n,other):
            ends=bynet[net]
            paths.append(pair(*ends) if len(ends)==2 else None)
        pairs.append([n,other,lengths,abs(lengths[0]-lengths[1]),min(gaps,default=None),[via_counts[s] for s in (n,other)],paths])
    refs=defaultdict(list)
    for l,objects in cu.items():
        for kind,n,g,z in objects:
            if ground(n) and kind in ('fill','pour'):refs[l,n].append(g)
    planes={k:sh.union_all(v) for k,v in refs.items()}
    for g in planes.values():sh.prepare(g)
    breaks=[]
    for n,l,w,line,z in tracks:
        if ground(n):continue
        options=[(k,g) for k,g in planes.items() if abs(layers.index(l)-layers.index(k[0]))==1]
        if not options:continue
        if not any(g.covers(line) for k,g in options):
            breaks.append([z,n,l,min(line.difference(g).length for k,g in options)])
    barrels=[]
    for n,pt,d,h,z in vias:
        near=min((pt.distance(other)-.5*(d+od) for _,other,od,_,tag in vias if tag!=z),default=None)
        barrels.append([z,n,d,h,near,math.pi*h])
    gnd=[(m,q,tag) for m,q,d,h,tag in vias if ground(m) and sum(g.intersects(q.buffer(d/2)) for (l,s),g in planes.items() if s==m)>=2]
    for row,(_,pt,_,_,z) in zip(barrels,vias):
        row.append(min(((pt.distance(q),tag,m) for m,q,tag in gnd if tag!=z),default=None))
    bodies={r:sh.union_all([pads[x]['ob'] for x in pins_]).envelope for r,pins_ in comp.items()}
    spacing=[]
    for r,b in bodies.items():
        nearest=min(((b.distance(g),s) for s,g in bodies.items() if s!=r),default=None)
        spacing.append([r,nearest,b.distance(edge) if edge is not None else None])
    # Identify candidate shared straight copper at measurement takeoffs.
    shared=[]
    for (pin,tap,*_),_ in kelvin:
        n=pads[pin]['net']
        others=[k for k in bynet[n] if k.startswith(('Q','L','J'))]
        for start in pins[pin]:
            for end,length in graph[start]:
                if not length:continue
                reached={start}
                todo=[end]
                while todo:
                    cur=todo.pop()
                    if cur in reached:continue
                    reached.add(cur)
                    todo.extend(b for b,_ in graph[cur] if b not in reached)
                reached.discard(start)
                if reached.intersection(pins[tap]) and any(reached.intersection(pins[k]) for k in others):
                    shared.append([pin,tap,start[1:],end[1:],length])
    connectors={h['id']:[v['x']*M,-v['y']*M,v['angle'],v['layerId']] for h,v in p['COMPONENT']}
    orientations={v['value']:connectors[v['parentId']] for h,v in p['ATTR'] if v.get('key')=='Designator' and v['parentId'] in connectors and str(v.get('value')).startswith(('J','CN','P'))}
    # Keep one narrowest modeled straight cross-section for each net.
    necks={}
    for row in segments:
        if row[5] and (row[1] not in necks or row[5]<necks[row[1]][5]):
            necks[row[1]]=row
    return dict(narrowest_segments=necks,connector_pose=orientations,shared_starts=shared,copper_mm=thickness,components=comp,decoupling=dec,gates=gates,kelvin=kelvin,loops=loops,differential=pairs,
                segments=segments,vias=barrels,reference_gaps=breaks,placement=spacing)
