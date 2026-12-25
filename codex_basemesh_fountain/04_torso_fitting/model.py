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
F=[]
for j in range(len(rows)-1):
 for i in range(N):
  a=N*j+i;z=N*j+(i+1)%N
  F.append((a,a+N,z+N,z))
m=b.data.meshes.new('Open quad torso');m.from_pydata(surface(),[],F);m.update()
o=b.data.objects.new('Ruanxing | Torso study',m);b.context.collection.objects.link(o)
b.context.view_layer.objects.active=o;o.select_set(True)
for f in m.polygons:f.use_smooth=True
o.shape_key_add(name='Basis')
for name,D in [('Chest contour',surface(1,0)),('Hip contour',surface(0,1))]:
 k=o.shape_key_add(name=name,from_mix=False)
 for pt,v in zip(k.data,D):pt.co=v
 k.value=1
for j,row in enumerate(rows):
 g=o.vertex_groups.new(name='Y%03d'%row[0]);g.add(list(range(j*N,(j+1)*N)),1,'REPLACE')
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
  sp=area.spaces.active;sp.region_3d.view_distance=1.05;sp.region_3d.view_perspective='ORTHO';sp.overlay.show_floor=False
  sp.region_3d.view_rotation=(.7071,.7071,0,0)
b.ops.wm.save_as_mainfile(filepath=str(p/'Torso.blend'))
