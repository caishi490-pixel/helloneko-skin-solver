import bpy,bmesh,os,sys
from pathlib import Path
p=Path(__file__).parent
def inspect(m):
 b=bmesh.new(); b.from_mesh(m)
 assert all(v.link_faces for v in b.verts)
 assert all(e.is_boundary or e.is_manifold for e in b.edges)
 assert all(f.calc_area()>1e-9 for f in b.faces)
 r=(len(b.verts)-len(b.edges)+len(b.faces),sum(e.is_boundary for e in b.edges))
 b.free()
 return r
if '--verify' in sys.argv:
 o=bpy.context.active_object
 deps=bpy.context.evaluated_depsgraph_get()
 m=o.evaluated_get(deps).data
 print('REOPEN',len(m.polygons),inspect(m))
 assert inspect(m)==(-2,0)
else:
 for label,count,bound in [('one',3024,160),('seam',2976,168),('slot',2688,208),('two',2976,168)]:
  bpy.ops.wm.read_factory_settings(use_empty=True)
  bpy.ops.wm.obj_import(filepath=str(p/(label+'.obj')),forward_axis='NEGATIVE_Y',up_axis='Z')
  o=bpy.context.active_object
  print('BASE',label,len(o.data.polygons),inspect(o.data))
  assert len(o.data.polygons)==count and inspect(o.data)[1]==bound
 for f in o.data.polygons:f.use_smooth=True
 s=o.modifiers.new('Wall','SOLIDIFY');s.thickness=1.0
 b=o.modifiers.new('Rim','BEVEL');b.width=.22;b.segments=3;b.limit_method='ANGLE';b.angle_limit=.58;b.harden_normals=True
 o.location.z=-85
 for a in bpy.context.screen.areas:
  if a.type=='VIEW_3D':
   a.spaces.active.region_3d.view_distance=260
   a.spaces.active.overlay.show_floor=False
 bpy.ops.wm.save_as_mainfile(filepath=str(p/'Nozzles.blend'))
