import bpy as b,math
from pathlib import Path
p=Path(__file__).parent
o=b.context.active_object;sc=b.context.scene
o.modifiers.clear()
for f in o.data.polygons:f.use_smooth=False
for col in [(.74,.8,.88,1),(.006,.012,.024,1)]:
 m=b.data.materials.new('Display');m.diffuse_color=col;o.data.materials.append(m)
sc.display.shading.color_type='MATERIAL'
sc.display.shading.show_cavity=False
sc.display.shading.light='FLAT'
sc.world.color=(.10,.13,.18)
b.ops.object.camera_add(location=(0,-6,0),rotation=(math.pi/2,0,0))
cam=b.context.object;cam.data.type='ORTHO';sc.camera=cam
obs=[o]
for i in range(3):
 u=o.copy();b.context.collection.objects.link(u);obs.append(u)
def view(name,angles,xs,z,scale,W,H,width):
 for j,u in enumerate(obs):
  u.hide_render=j>=len(xs)
  if u.hide_render:continue
  u.rotation_euler.z=math.radians(angles[j]);u.location.x=xs[j]
  u.modifiers.clear()
  w=u.modifiers.new('Edge overlay','WIREFRAME');w.use_replace=False;w.material_offset=1;w.thickness=width;w.offset=1;w.use_even_offset=False
 cam.location.z=z;cam.data.ortho_scale=scale
 sc.render.resolution_x=W;sc.render.resolution_y=H
 sc.render.filepath=str(p/name);b.ops.render.render(write_still=True)
view('Raw.png',[0,-90,180],[-.91,0,.91],-.33,3.08,2640,1580,.00155)
import bmesh;q=bmesh.new();q.from_mesh(o.data);bmesh.ops.delete(q,geom=[v for v in q.verts if abs(v.co.x)>.23],context='VERTS');q.to_mesh(o.data);q.free()
view('Pelvis.png',[0,-48,180],[-.382,0,.382],-.282,1.16,2160,880,.00088)
view('Knee.png',[0,-90,180],[-.382,0,.382],-.88,1.14,1800,1800,.001)


