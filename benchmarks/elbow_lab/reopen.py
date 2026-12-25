"""Independently validate a previously saved .blend in background mode."""
from pathlib import Path
import bpy,json,sys
import numpy as np
from mathutils.bvhtree import BVHTree
if not bpy.app.background: raise RuntimeError('Background only')
root=Path(__file__).resolve().parent
scene=bpy.context.scene
data=json.loads((root/'final_data.json').read_text(encoding='utf8'))
j=json.loads((root/'blender_check.json').read_text(encoding='utf8'))
assert scene.frame_start==1 and scene.frame_end==301 and scene.frame_current==121
meshes={o['experiment']:o for o in scene.objects if o.type=='MESH' and 'experiment' in o}
assert set(meshes)==set(data['candidates']) and len(meshes)==6
max_w=max_err=0.
for key,obj in meshes.items():
    assert len(obj.data.vertices)==5640
    assert obj['lock_id']==data['final']['id']
    assert obj.modifiers[0].type=='ARMATURE'
    actual=np.zeros((5640,3))
    for v in obj.data.vertices:
        for g in v.groups:
            actual[v.index,['Upper','Forearm','Guide'].index(obj.vertex_groups[g.group].name)]=g.weight
    W=np.asarray(data['candidates'][key]['mesh']).reshape(5640,2)
    expected=np.column_stack([1-W.sum(1),W])
    max_w=max(max_w,float(np.max(np.abs(actual-expected))))
    assert np.allclose(actual.sum(1),1.) and actual.min()>=0.
assert max_w<1.e-6
obj=meshes['contact'];W=np.asarray(data['candidates']['contact']['mesh']).reshape(5640,2)
p=np.array([tuple(v.co) for v in obj.data.vertices])*1000
faces=[tuple(f.vertices) for f in obj.data.polygons]
for frame in [1,46,91,121,136,146,150,151,152,181,256,301]:
    scene.frame_set(frame)
    dg=bpy.context.evaluated_depsgraph_get()
    ev=obj.evaluated_get(dg)
    v=np.array([tuple(v.co) for v in ev.data.vertices])*1000
    deg=min(frame-1,301-frame);a=np.deg2rad(deg)
    z=(p[:,0]+1j*p[:,1])*(1+W[:,0]*(np.exp(1j*a)-1)+W[:,1]*(np.exp(.5j*a)-1))
    err=np.linalg.norm(v-np.stack([z.real,z.imag,p[:,2]],axis=-1),axis=-1).max()
    max_err=max(max_err,float(err))
    tree=BVHTree.FromPolygons((v/1000).tolist(),faces,all_triangles=False,epsilon=0.)
    hits=sum(1 for i,k in tree.overlap(tree) if i<k and set(faces[i]).isdisjoint(faces[k]))
    expected=j['frames']['contact'][str(deg)]['nonadjacent_pairs']
    assert bool(hits)==bool(expected),(deg,hits,expected)
assert max_err<.002,max_err
report=dict(objects=len(meshes),vertices=5640,frames_checked=12,max_weight_error=max_w,max_pose_error_mm=max_err)
(root/'reopen.json').write_text(json.dumps(report,indent=2),encoding='utf8')
print('Saved rig PASS',report)
