"""Run in a NEW, factory-startup background Blender process, never in a working scene."""
import bpy, json, math, sys, numpy as np
from pathlib import Path
from mathutils import Vector, Quaternion
from mathutils.bvhtree import BVHTree
if not bpy.app.background or '--factory-startup' not in sys.argv:
    raise RuntimeError('Use --background --factory-startup only')
root=Path(__file__).resolve().parent
data=json.loads((root/'final_data.json').read_text(encoding='utf8'))
scene=bpy.context.scene
for ob in list(bpy.data.objects):bpy.data.objects.remove(ob,do_unlink=True)
for col in list(bpy.data.collections):bpy.data.collections.remove(col)
scene.frame_start=1;scene.frame_end=301;scene.render.fps=50
scene.unit_settings.system='METRIC';scene.unit_settings.length_unit='MILLIMETERS'
scene.render.resolution_x=1920; scene.render.resolution_y=1080
scene.render.resolution_percentage=100
scene.render.engine='BLENDER_WORKBENCH'
scene.display.shading.light='STUDIO';scene.display.shading.color_type='VERTEX'
scene.display.shading.show_cavity=True
scene.world.color=(0.035,.044,.060)
x=np.array(data['x'])/1000; r=np.array(data['r'])/1000
n=len(x);m=data['m'];phi=np.arange(m)*2*np.pi/m
pts=np.stack([np.broadcast_to(x[:,None],(n,m)),r[:,None]*np.cos(phi),.89*r[:,None]*np.sin(phi)],axis=-1).reshape((-1,3))
faces=[]
for i in range(n-1):
    for j in range(m):
        a=i*m+j; b=i*m+(j+1)%m
        faces.extend([(a,b,b+m),(a,b+m,a+m)])
faces.extend([tuple(reversed(range(m))),tuple(range((n-1)*m,n*m))])
palette=np.array([[.085,.32,.85],[.97,.32,.055],[.035,.72,.52]])
mat=bpy.data.materials.new('Weights | Upper - Forearm - Guide')
mat.use_nodes=True
nodes=mat.node_tree.nodes
attr=nodes.new('ShaderNodeVertexColor');attr.layer_name='Influence'
mat.node_tree.links.new(attr.outputs['Color'],nodes.get('Principled BSDF').inputs['Base Color'])
def put(o,col,location):
    col.objects.link(o);o.location=location;o.rotation_euler=(math.pi/2,0,0)
def activate(o):
    bpy.ops.object.select_all(action='DESELECT')
    o.select_set(True)
    bpy.context.view_layer.objects.active=o
def make(name,label,row,column):
    col=bpy.data.collections.new(label);scene.collection.children.link(col)
    pos=((column-1)*.64,0,.115-row*.50)
    d=data['candidates'][name]
    p=np.array(d['p'][:2])/1000
    add_guide=d['p'][7]>0
    arm=bpy.data.armatures.new(label+' | skeleton')
    rig=bpy.data.objects.new(label+' | controls',arm);put(rig,col,pos)
    arm.display_type='STICK'; rig.show_in_front=True
    activate(rig); bpy.ops.object.mode_set(mode='EDIT')
    joint=(float(p[0]),float(p[1]),0)
    upper=arm.edit_bones.new('Upper'); upper.head=(-.3,0,0);upper.tail=joint
    fore=arm.edit_bones.new('Forearm');fore.head=joint;fore.tail=(.26,0,0);fore.parent=upper;fore.use_connect=True
    if add_guide:
        guide=arm.edit_bones.new('Guide');guide.head=joint;guide.tail=(joint[0]+.055,joint[1],0);guide.parent=upper;guide.use_connect=True
    for bone in arm.edit_bones:bone.align_roll(Vector((0.,0.,1.)))
    bpy.ops.object.mode_set(mode='OBJECT')
    b=rig.pose.bones['Forearm'];b.rotation_mode='XYZ'
    for frame,ang in [(1,0),(151,150),(301,0)]:
        b.rotation_euler.z=math.radians(ang);b.keyframe_insert('rotation_euler',index=2,frame=frame)
    action=rig.animation_data.action
    for layer in action.layers:
        for strip in layer.strips:
            for bag in strip.channelbags:
                for fc in bag.fcurves:
                    for k in fc.keyframe_points:k.interpolation='LINEAR'
    if add_guide:
        h=rig.pose.bones['Guide'];h.rotation_mode='XYZ'
        # Native local copy-rotation with half influence, no scripted drivers.
        c=h.constraints.new('COPY_ROTATION');c.name='Half-angle guide';c.target=rig;c.subtarget='Forearm'
        c.owner_space='LOCAL';c.target_space='LOCAL';c.influence=.5
    mesh=bpy.data.meshes.new(label+' | 5640 verts')
    mesh.from_pydata(pts.tolist(),[],faces);mesh.update()
    for f in mesh.polygons: f.use_smooth=len(f.vertices)==3
    obj=bpy.data.objects.new(label+' | skin',mesh);put(obj,col,pos)
    w=np.array(d['mesh']).reshape((-1,2))
    w=np.column_stack((1-w.sum(1),w))
    colors=mesh.color_attributes.new(name='Influence',type='FLOAT_COLOR',domain='POINT')
    colors.data.foreach_set('color',np.column_stack((w@palette,np.ones(len(w)))).astype(np.float32).ravel())
    mesh.materials.append(mat)
    for k,group in enumerate(['Upper','Forearm','Guide'] if add_guide else ['Upper','Forearm']):
        g=obj.vertex_groups.new(name=group)
        for idx in np.where(w[:,k]>0)[0]:g.add([int(idx)],float(w[idx,k]),'REPLACE')
    mod=obj.modifiers.new('LBS','ARMATURE');mod.object=rig;mod.use_deform_preserve_volume=False
    obj['experiment']=name;obj['lock_id']=data['final']['id']
    font=bpy.data.curves.new(label,'FONT');font.body=label;font.size=.024;font.align_x='LEFT'
    tag=bpy.data.objects.new(label+' | label',font);put(tag,col,(pos[0]-.30,0,pos[2]-.108))
    return obj,rig,w,p
layouts=[('rigid','A    Frozen',0,0),('base','B    Diffusion',0,1),('contact','C    Contact-aware',0,2),
         ('hard','D    Hard split',1,0),('solve','E    First search + guide',1,1),('smooth','F    Smooth diffusion',1,2)]
objects={k:make(k,label,i,j) for k,label,i,j in layouts}
for deg in [0,45,90,118,120,135,145,150]:
    scene.timeline_markers.new(f'{deg} deg',frame=deg+1)
def check(obj,rig,w,p,deg,dg,collision):
    evaluated=obj.evaluated_get(dg)
    vs=np.empty(pts.size,dtype=np.float32)
    evaluated.data.vertices.foreach_get('co',vs)
    vs=vs.reshape((-1,3)).astype(float)
    v=pts[:,0]+1j*pts[:,1];z=p[0]+1j*p[1];a=np.deg2rad(deg)
    target=v+(v-z)*(w[:,1]*(np.exp(1j*a)-1)+w[:,2]*(np.exp(1j*a/2)-1))
    ref=np.stack([target.real,target.imag,pts[:,2]],axis=1)
    err=np.linalg.norm(vs-ref,axis=1).max()*1000
    result=dict(error_mm=float(err))
    if collision:
        tree=BVHTree.FromPolygons(vs.tolist(),faces,all_triangles=False,epsilon=0.)
        pairs=[(i,j) for i,j in tree.overlap(tree) if i<j and set(faces[i]).isdisjoint(faces[j])]
        result['nonadjacent_pairs']=len(pairs)
        if pairs:
            ids={idx for pair in pairs for face in pair for idx in faces[face]}
            result['rest_x_mm']=[round(1000*float(fn(pts[list(ids),0])),1) for fn in [min,max]]
            if deg>=0:
                result['hit_vertices']=sorted(ids)
    return result
logs={k:{} for k in objects}
for deg in range(151):
    scene.frame_set(deg+1)
    if deg%25==0:print('Checking',deg,flush=True)
    dg=bpy.context.evaluated_depsgraph_get()
    for k,args in objects.items():
        logs[k][deg]=check(*args,deg,dg,True)
thickness={}
for scale in [.85,1.15]:
    thickness[str(scale)]={}
    for deg in data['refined']['plan']['fresh']:
        scene.frame_set(deg+1)
        dg=bpy.context.evaluated_depsgraph_get()
        obj,rig,w,p=objects['contact']
        # Linear mapping in the rest points; scale the profile about the transformed axis.
        vs=np.empty(pts.size,dtype=np.float32)
        obj.evaluated_get(dg).data.vertices.foreach_get('co',vs)
        vs=vs.reshape((-1,3)).astype(float)
        a=np.deg2rad(deg)
        factor=1.+w[:,1]*(np.exp(1j*a)-1)+w[:,2]*(np.exp(1j*a/2)-1)
        shift=1j*pts[:,1]*(scale-1)*factor
        vs+=np.stack([shift.real,shift.imag,pts[:,2]*(scale-1)],axis=1)
        tree=BVHTree.FromPolygons(vs.tolist(),faces,all_triangles=False,epsilon=0.)
        thickness[str(scale)][deg]=sum(1 for i,j in tree.overlap(tree) if i<j and set(faces[i]).isdisjoint(faces[j]))
info=dict(thickness=thickness,blender=bpy.app.version_string,lock=data['final']['id'],frames=logs)
(root/'blender_check.json').write_text(json.dumps(info,indent=2),encoding='utf8')
err=max(v['error_mm'] for rec in logs.values() for v in rec.values())
print('MAX DEVIATION mm',err,flush=True)
if err>.002:raise AssertionError('Blender deformation mismatch')
scene.frame_set(121)
activate(objects['contact'][1]);bpy.ops.object.select_all(action='DESELECT')
view=(0,0,.01)
for screen in bpy.data.screens:
    for area in screen.areas:
        if area.type=='VIEW_3D':
            sp=area.spaces.active;sp.region_3d.view_distance=1.84
            sp.region_3d.view_location=view;sp.region_3d.view_perspective='ORTHO'
            sp.region_3d.view_rotation=Quaternion((math.sqrt(.5),math.sqrt(.5),0,0))
            sp.shading.type='SOLID';sp.shading.color_type='VERTEX';sp.shading.show_cavity=True
            sp.overlay.show_floor=False;sp.overlay.show_cursor=False;sp.overlay.show_axis_x=False
            sp.overlay.show_axis_y=False;sp.overlay.show_ortho_grid=False
camdata=bpy.data.cameras.new('Overview');cam=bpy.data.objects.new('Overview',camdata)
put(cam,scene.collection,view);cam.location.y=-4.;camdata.type='ORTHO';camdata.ortho_scale=2.04
scene.camera=cam;cam.hide_set(True)
bpy.context.preferences.filepaths.save_version=0
bpy.ops.wm.save_as_mainfile(filepath=str(root/'ElbowLab.blend'),compress=True)
# Optional Workbench still for local quality control.
if '--preview' in sys.argv:
    scene.render.filepath=str(root/'overview.png')
    bpy.ops.render.render(write_still=True)


