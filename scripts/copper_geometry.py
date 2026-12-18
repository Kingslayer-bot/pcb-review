from easyeda_native import split,MM_PER_MIL as M,LAYERS as lay,native_id as idx
from collections import defaultdict
from math import hypot,pi
from math import radians,cos,sin,atan2,tan
from itertools import chain
import shapely as sh
from shapely import Point,Polygon,MultiPolygon,LineString,box,union_all,STRtree
def xy(x,y,scale=M):return x*scale,-y*scale
def coords(seq,scale):
 pts=[xy(*seq[:2],scale)];i=2
 while i<len(seq):
  if seq[i]=='L':i+=1
  if seq[i]=='ARC':
   th=-radians(seq[i+1]);i+=2
   a,b=pts[-1];c,d=xy(*seq[i:i+2],scale);i+=2
   if abs(th)<1e-5:pts.append((c,d));continue
   h=(a+c)/2-(d-b)*.5/tan(th/2);k=(b+d)/2+(c-a)*.5/tan(th/2)
   a0=atan2(b-k,a-h);r=hypot(a-h,b-k)
   nq=max(3,int(abs(th)*24))
   pts.extend((h+r*cos(a0+th*j/nq),k+r*sin(a0+th*j/nq))for j in range(1,nq));pts.append((c,d))
  else:
   a,b=seq[i:i+2];i+=2;pts.append(xy(a,b,scale))
 return pts
def polys(paths,scale):
 pp=[coords(s,scale)for s in paths]
 return Polygon(pp[0],pp[1:]).buffer(0)
def read_board(f,blocks=None):
 if blocks is None:blocks=split(f)
 rd={b[0][1]['uuid']:b for b in blocks};d=next(b for b in blocks if b[0][1]['docType']=='PCB')
 p=defaultdict(list)
 for h,v in d:
  if v:p[h['type']].append((h,v))
 dd=defaultdict(dict)
 for h,v in p['ATTR']:dd[v['parentId']][v['key']]=v.get('value')
 nmap={(r,no,id):v.get('padNet','')or'' for h,v in p['PAD_NET'] for _,r,no,id in [idx(h)]}
 pdecl={h['id']:v for h,v in p['POUR']}
 cu=defaultdict(list);pads=defaultdict(dict);holes=[];vs=[];tracks=[];generated=[]
 def pad(v,no,n,xx=0,yy=0,ag=0):
  pp=v['defaultPad'];a,b=v['centerX'],v['centerY']
  u,w=xy(xx+a*cos(ag)-b*sin(ag),yy+a*sin(ag)+b*cos(ag))
  dx,dy=(pp[k]*M/2 for k in ('width','height'))
  if not min(dx,dy)>0:return
  r=pp.get('radius',0)*M if pp.get('radius') else 0
  if pp['padType']=='ELLIPSE':g=sh.affinity.scale(Point(0,0).buffer(1,24),dx,dy)
  elif pp['padType']=='OVAL':
   r=min(dx,dy);g=LineString([(-dx+r,-dy+r),(dx-r,dy-r)]).buffer(r,24)
  elif r>0 and r<min(dx,dy):g=box(-dx+r,-dy+r,dx-r,dy-r).buffer(r,24)
  else:g=box(-dx,-dy,dx,dy)
  g=sh.affinity.translate(sh.affinity.rotate(g,-(ag*180/pi+v['padAngle']),origin=(0,0)),u,w)
  ls=tuple(q for q in (1,15,16,2) if q in allowed) if v['layerId']==12 else (v['layerId'],)
  for l in ls:
   if n:cu[l].append(('pad',n,g,no))
  if (hole:=v.get('hole')) and hole.get('width',0)>0:
   holes.append((no,n,Point(u,w).buffer(hole['width']*M/2,24),v.get('plated'),hole['width']*M,ls))
  pads[no]=dict(net=n,layers=ls,center=(u,w),ob=g)
 allowed={v['layerId']for h,v in p['LAYER'] if v['layerId'] in lay and v['use']}
 for h,v in p['PAD']:pad(v,v['num'],v['netName']or'')
 for h,c in p['COMPONENT']:
  uid=h['id'];a=dd[uid]
  for ph,v in rd[a['Footprint']]:
   if ph['type']=='PAD':pad(v,a['Designator']+'.'+v['num'],nmap.get((uid,v['num'],ph['id']),''),c['x'],c['y'],radians(c['angle']))
 for h,v in p['LINE']:
  n=v.get('netName');l=v.get('layerId')
  if not n or l not in allowed:continue
  a=xy(v['startX'],v['startY']);b=xy(v['endX'],v['endY']);w=v['width']*M
  tr=LineString([a,b]);tracks.append((n,l,w,tr,h['id']))
  cu[l].append(('line',n,tr.buffer(w/2,16),h['id']))
 for h,v in p['FILL']:
  n=v['netName'];l=v['layerId'];g=polys(v['path'],M)
  cu[l].append(('fill',n,g,h['id']))
 for h,v in p['POURED']:
  uid=idx(h)[1];po=pdecl[uid];n=po['netName'];l=po['layerId'];items=[]
  for e in v['pourFill']:
   g=polys(e['path'],.254) if e['fill'] else LineString(coords(e['path'][0],.254)).buffer(e['strokeWidth']*.127,16)
   items.append(g)
  reg=union_all(items)
  cu[l].append(('pour',n,reg,po['name']))
  generated.append((l,n,po['name'],reg))
 for h,v in p['VIA']:
  n=v.get('netName','');u,w=xy(v['centerX'],v['centerY']);z=v['viaDiameter']*M;di=v['holeDiameter']*M
  p0=Point(u,w);ob=p0.buffer(z/2,24)
  vs.append((n,p0,z,di,h['id']))
  if v.get('viaType','NORMAL')!='NORMAL':raise ValueError('Unsupported blind/buried span')
  for l in allowed-set(v.get('unusedInnerLayers') or []):cu[l].append(('via',n,ob,h['id']))
  holes.append((h['id'],n,p0.buffer(di/2,24),True,di,tuple(allowed)))
 edge=None
 return p,edge,pads,holes,vs,tracks,cu,generated
