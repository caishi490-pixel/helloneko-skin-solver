import bpy as b,math,csv
from math import cos,sin,exp,pi
from pathlib import Path
p=Path(__file__).parent
b.ops.wm.read_factory_settings(use_empty=True)
rows=[list(map(float,r[:4])) for r in list(csv.reader(open(p/'profile.csv')))[1:]]
import numpy as np
Y=np.array([r[0] for r in rows])
raw=np.array(rows)
grid=np.arange(Y[0],Y[-1]+1)
for col,rad in [(1,5.5),(2,4.0),(3,5.5)]:
 v=np.interp(grid,Y,raw[:,col])
 for r in rows:
  w=np.exp(-.5*((grid-r[0])/rad)**2)
  r[col]=float(w@v/w.sum())
N=64
def G(x,m,w):return exp(-((x-m)/w)**2)
def surface(chest=0,hip=0):
 P=[]
 for y,r,a,d in rows:
  c=(a+d)/2;h=(d-a)/2
  front=[];back=[]
  for i in range(N):
   t=i*2*pi/N;x=abs(cos(t));q=abs(sin(t))
   front.append(q*(h+chest*G(y,250,29)*(10*G(x,.46,.43)-1.5*G(x,0,.26))))
   back.append(q*(h+hip*G(y,419,40)*(7*G(x,.37,.39)-1.8*G(x,0,.22))))
  for i in range(N):
   t=i*2*pi/N;u=cos(t);v=sin(t)
   depth=back[i]/max(back) if v>0 else -front[i]/max(front)
   # mild shoulder cap and clavicular contour
   depth+=.045*G(y,204,22)*G(abs(u),.76,.19)*v
   z=305-y
   P.append((r*u*.002,(c+h*depth-785)*.002,z*.002))
 return P
import bmesh
rows=rows[:-3]
P=[];F=[]
def point(x,y,z):
 P.append((x,y,z));return len(P)-1
def join(a,b):
 assert len(a)==len(b)
 for i in range(len(a)):F.append((a[i-1],b[i-1],b[i],a[i]))
def cap(a):F.append(tuple(a))
def circle(n,fn,offset=0):return [point(*fn(offset+i*2*pi/n)) for i in range(n)]
def build(ch,hip):
 P.clear();F.clear()
 for x,y,z in surface(ch,hip):point(x*500,y*500+785,305-z*500)
 def idx(j,i):return j*N+i%N
 for j in range(len(rows)-1):
  for i in range(N):
   if 4<=j<10 and (i+5)%32<10:continue
   F.append((idx(j,i),idx(j,i+1),idx(j+1,i+1),idx(j+1,i)))
 # A shared perineal arc joins the two open half rings.
 J=len(rows)-1
 bridge=[point(0,850-111*k/16,415+30*sin(pi*k/16)**.72) for k in range(1,16)]
 for s in [1,-1]:
  a=[idx(J,16+s*(k-32)) if s==1 else idx(J,48-k) for k in range(33)]+bridge
  for z,x,r,f,d in [(434,41.6,39.4,739,849),(451,41.8,39.3,737,842),(472,41.5,39,736,836),(500,40.5,35.5,738,832),(540,38,30,744,824),(575,36,26,752,817),(598,35.5,24,755,814),(610,35.5,24,753,814),(622,36,23,755,815),(639,39,23,762,819),(662,43,25,766,826),(687,44,25.5,768,829),(714,45,24,769,826),(746,45,20,772,820),(781,44,16,775,814),(809,43,14,775,810),(831,43,13.5,774,809),(842,43,14.5,772,809),(851,43,14,768,810),(861,43,14,759,812),(874,43,15,742,816),(884,43,17,723,818),(890,43,19,710,818),(897,43,20,706,815),(902,43,19,710,809),(905,43,16,717,792)]:
   def leg(t):
    u,v=cos(t),sin(t)
    w=1-.20*G(z,876,15)*v
    return s*(x+r*u*w),(f+d)/2+(d-f)*v/2,z+max(0,450-z)*max(0,-u)**3
   b1=circle(48,leg,-2*pi/3)
   join(a,b1);a=b1
  cap(a)
  # Shoulder aperture: 10 circumferential edges by six vertical edges.
  def root(j,k):return idx(j,k if s==1 else 32-k)
  a=[root(4,i) for i in range(5)]+[root(j,5) for j in range(4,10)]+[root(10,i) for i in range(5,-5,-1)]+[root(j,-5) for j in range(10,4,-1)]+[root(4,i) for i in range(-5,0)]
  for x,y,z,r,h,angle in [(81,798,218,22,24,31),(89,798,234,20,21,30),(98,798,252,18,19,31),(111,799,274,16,17,33),(127,800,297,14,15,39),(134,801,305,13.5,15,43),(145,802,318,15,16,43),(159,803,335,14,15,42),(177,804,357,11,12,43),(193,806,379,9,10,41),(199,807,388,9,9,41),(207,808,398,12,8,42),(216,808,408,14,7,42),(222,808,415,14,6,42)]:
   ang=math.radians(angle)
   b1=circle(32,lambda t:(s*(x+r*cos(t)*cos(ang)),y+h*sin(t),z-r*cos(t)*sin(ang)))
   join(a,b1);a=b1
  # Palm rim split into five adjacent loops sharing web edges.
  def at(i):return a[(24+i)%32]
  for k,(dx,dz,w) in enumerate([(1,25,3.7),(16,36,3.3),(24,35,3.3),(28,28,3),(26,19,2.6)]):
   def palm(i):return a[(16+i)%32]
   q=[palm(i) for i in range(3*k,3*k+4)]+[palm(i) for i in range(31-3*k-3,32-3*k)]
   cx,cy,cz=[sum(P[i][d] for i in q)/8 for d in range(3)]
   for t,h in [(.22,1),(.58,.88),(.9,.74),(1,.53)]:
    ang=math.atan2(dx,dz)
    nxt=circle(8,lambda v:(cx+s*(dx*t+w*h*cos(v)*cos(ang)),cy+w*h*sin(v),cz+dz*t-w*h*cos(v)*sin(ang)),pi+pi/8)
    join(q,nxt);q=nxt
   cap(q)
 # neck continues up into jaw and cranium
 a=list(range(N))
 for z,r,f,d,tilt in [(155,17,774,814,0),(151,17,767,816,0),(147,21,750,819,7),(139,30,744,826,9),(127,38,742,831,8),(115,44,739,834,4),(108,46,733,835,1),(103,47,740,835,0),(94,48,742,834,0),(82,50,739,831,0),(65,47,744,825,0),(52,39,751,818,0),(43,27,761,808,0),(38,14,773,797,0),(36,6,780,790,0)]:
  def head(t):
   u,v=cos(t),sin(t)
   return r*u,(f+d)/2+(d-f)*v/2+max(0,-v)**3*(7*G(z,108,5)*(1-G(u,0,.14))+2*G(z,94,6)*G(abs(u),.42,.18)),z-tilt*v
  q=circle(64,head);join(a,q);a=q
 cap(a)
 # Relax only the shoulder junction, keeping the section landmarks elsewhere.
 adj=[set() for _ in P]
 for face in F:
  for k,i in enumerate(face):
   adj[i].add(face[k-1]);adj[face[k-1]].add(i)
 Q=np.array(P)
 active=[i for i,(x,y,z) in enumerate(P) if 36<abs(x)<107 and 180<z<268 and adj[i]]
 for _ in range(10):
  Q[active]=[.52*Q[i]+.48*Q[list(adj[i])].mean(axis=0) for i in active]
 P[:]=Q.tolist()
 return [(x*.002,(y-785)*.002,(305-z)*.002) for x,y,z in P]
base=build(0,0);C=build(1,0);H=build(0,1)
used=sorted(set(i for f in F for i in f));ids={i:j for j,i in enumerate(used)}
m=b.data.meshes.new('Continuous body')
m.from_pydata([base[i] for i in used],[],[tuple(ids[i] for i in f) for f in F]);m.update()
bm=bmesh.new();bm.from_mesh(m);bmesh.ops.recalc_face_normals(bm,faces=list(bm.faces));bm.to_mesh(m);bm.free()
o=b.data.objects.new('Apose body',m);b.context.collection.objects.link(o)
b.context.view_layer.objects.active=o;o.select_set(True)
for f in m.polygons:f.use_smooth=True
o.shape_key_add(name='Basis')
for name,D in [('Chest contour',C),('Hip contour',H)]:
 k=o.shape_key_add(name=name,from_mix=False)
 for pt,i in zip(k.data,used):pt.co=D[i]
 k.value=1
for j,row in enumerate(rows):
 g=o.vertex_groups.new(name='Y%03d'%row[0]);g.add([ids[i] for i in range(j*N,(j+1)*N) if i in ids],1,'REPLACE')
s=o.modifiers.new('Surface','SUBSURF');s.levels=2;s.render_levels=2
o['scale_note']='2 mm/px display scale only; not measured'
scene=b.context.scene
scene.render.engine='BLENDER_WORKBENCH'
sh=scene.display.shading
sh.light='STUDIO';sh.color_type='SINGLE';sh.single_color=(.62,.64,.74)
sh.show_cavity=True;sh.cavity_type='BOTH';sh.show_specular_highlight=True
scene.world=b.data.worlds.new('World');scene.world.color=(.044,.05,.07)
scene.render.resolution_percentage=100
for area in b.context.screen.areas:
 if area.type=='VIEW_3D':
  sp=area.spaces.active;sp.region_3d.view_distance=3.2;sp.region_3d.view_location=(0,0,-.32);sp.region_3d.view_perspective='ORTHO';sp.overlay.show_floor=False
  sp.region_3d.view_rotation=(.7071,.7071,0,0)
b.ops.wm.save_as_mainfile(filepath=str(p/'Body.blend'))
