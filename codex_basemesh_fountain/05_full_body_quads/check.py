import bpy as b,bmesh,math
from pathlib import Path
from mathutils.bvhtree import BVHTree
p=Path(__file__).parent
o=b.context.active_object;sc=b.context.scene
o.modifiers[0].levels=2
for level,x,y in [(0,1,1),(1,1,1),(2,0,0),(2,1,0),(2,0,1),(2,1,1)]:
 o.data.shape_keys.key_blocks[1].value=x
 o.data.shape_keys.key_blocks[2].value=y
 o.modifiers[0].levels=level
 m=o.evaluated_get(b.context.evaluated_depsgraph_get()).data
 print('LEVEL',level,x,y)
 bm=bmesh.new();bm.from_mesh(m)
 tree=BVHTree.FromBMesh(bm);bm.faces.ensure_lookup_table()
 hits=[(i,j) for i,j in tree.overlap(tree) if i<j and not set(bm.faces[i].verts)&set(bm.faces[j].verts)]
 print('RESULT',len(m.vertices),len(m.polygons),sum(not e.is_manifold for e in bm.edges),len(hits),[tuple(round(v*500) for v in bm.faces[i].calc_center_median()) for i,j in hits[::max(1,len(hits)//8)]])
 assert not hits and all(e.is_manifold for e in bm.edges)
 bm.free()
for j,(ang,x) in enumerate([(0,-1.3),(-90,-.46),(-38,.25),(180,1.4)]):
 obj=o if j==0 else o.copy()
 if j:b.context.collection.objects.link(obj)
 obj.location.x=x
 obj.rotation_euler.z=math.radians(ang)
b.ops.object.camera_add(location=(0,-6,-.33),rotation=(math.pi/2,0,0))
cam=b.context.object;cam.data.type='ORTHO';cam.data.ortho_scale=4.06;sc.camera=cam
sc.render.resolution_x=1880;sc.render.resolution_y=924
sc.render.filepath=str(p/'Body.png');b.ops.render.render(write_still=True)

for ob in sc.objects:
 if ob.type=='MESH':
  ob.modifiers.clear()
  w=ob.modifiers.new('Edges','WIREFRAME');w.thickness=.00084;w.use_replace=True
sc.render.filepath=str(p/'BodyWire.png');b.ops.render.render(write_still=True)
