import bpy as b,bmesh,math
from pathlib import Path
p=Path(__file__).parent
o=b.context.active_object;sc=b.context.scene
ev=o.evaluated_get(b.context.evaluated_depsgraph_get());m=ev.data
bm=bmesh.new();bm.from_mesh(m)
print('CHECK',len(o.data.polygons),len(m.polygons),sum(e.is_boundary for e in bm.edges),min(f.calc_area() for f in bm.faces))
assert all(e.is_boundary or e.is_manifold for e in bm.edges)
assert all(f.calc_area()>1e-12 for f in bm.faces)
import numpy as np,csv
rows=list(csv.reader(open(p/'profile.csv')))[1:]
out=[]
for row in rows[1:-1]:
 y,r,a,d=map(float,row[:4]);z=(305-y)*.002
 cuts=[]
 for e in m.edges:
  l,h=[m.vertices[i].co for i in e.vertices]
  if min(l.z,h.z)<=z<max(l.z,h.z):cuts.append(l.lerp(h,(z-l.z)/(h.z-l.z)))
 if cuts:
  out.append([y,max(t.x for t in cuts)*500-r,min(t.y for t in cuts)*500+785-a,max(t.y for t in cuts)*500+785-d])
with open(p/'errors.csv','w',newline='') as f:
 w=csv.writer(f);w.writerow(['y','half_width_error','front_error','back_error']);w.writerows(out)
print('MAE',np.mean(abs(np.array(out)[:,1:]),axis=0))
for j,ang in enumerate([0,-40,-90,180]):
 obj=o if j==0 else o.copy()
 if j:b.context.collection.objects.link(obj)
 obj.location.x=(j-1.5)*.394
 obj.rotation_euler.z=math.radians(ang)
b.ops.object.camera_add(location=(0,-3,0),rotation=(math.pi/2,0,0))
cam=b.context.object;cam.data.type='ORTHO';cam.data.ortho_scale=1.64;sc.camera=cam
sc.render.resolution_x=1720;sc.render.resolution_y=700
for name in ['Gray','Wire']:
 if name=='Wire':
  for ob in sc.objects:
   if ob.type=='MESH':
    ob.modifiers.clear()
    w=ob.modifiers.new('Edges','WIREFRAME');w.thickness=.0007;w.use_replace=True
 sc.render.filepath=str(p/(name+'.png'));b.ops.render.render(write_still=True)
