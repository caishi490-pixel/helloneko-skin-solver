# SPDX-License-Identifier: GPL-3.0-or-later
"""根据星笺 V5 构建静态 V6，保留原有服装与姿势。"""
from math import acos, cos, exp, sin, pi
from pathlib import Path
import argparse
import hashlib
import sys
import bpy
import bmesh
from mathutils import Vector, Euler
from mathutils.bvhtree import BVHTree

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--input", type=Path, required=True, help="指定原始星笺 V5 彩模")
parser.add_argument("--output", type=Path, required=True, help="指定新 GLB 的保存位置")
args = parser.parse_args(sys.argv[sys.argv.index("--")+1:] if "--" in sys.argv else [])
SRC, OUT = args.input.resolve(), args.output.resolve()
if OUT.exists() or OUT.suffix.lower() != ".glb":
    parser.error("请选择尚不存在的 .glb 输出路径")
if hashlib.sha256(SRC.read_bytes()).hexdigest() != "f0b8adb29145fef77b53b04c685bd69c9d3addfcd1a745ced3ede674f2e953d9":
    parser.error("文件与星笺 V5 原始彩模不匹配，已停止修改。")
H = Vector((72, -55, 702))
BANG = Euler((-.165, 0, 0)).to_matrix()
HEAD = BANG @ Euler((0, .297, 0)).to_matrix()
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=str(SRC))
objects = bpy.data.objects


def sat(t):
    return min(1., max(0., t))


def smooth(t):
    x = sat(t)
    return x*x*(3-2*x)


def bell(x, width):
    return exp(-(x/width)**2)


def color(hexcode):
    return Vector([((v/255+.055)/1.055)**2.4 for v in bytes.fromhex(hexcode)])


def local(ob, v, r=HEAD):
    return r.transposed() @ ((ob.matrix_world @ v.co)*1000 - H)


def world(p, r=HEAD):
    return (H + r @ Vector(p))*.001


def source_colors(mesh):
    attr = mesh.color_attributes[0]
    if attr.domain == 'POINT':
        return [Vector(item.color[:3]) for item in attr.data]
    colors = [None]*len(mesh.vertices)
    for loop in mesh.loops:
        colors[loop.vertex_index] = Vector(attr.data[loop.index].color[:3])
    return colors


def paint(ob, name, colors):
    mesh = ob.data
    for a in list(mesh.color_attributes):
        mesh.color_attributes.remove(a)
    attr = mesh.color_attributes.new('Color', 'FLOAT_COLOR', 'POINT')
    assert len(colors) == len(attr.data), ob.name
    attr.data.foreach_set('color', [x for c in colors for x in (*c, 1.)])
    mesh.color_attributes.active_color = attr
    m = bpy.data.materials.get(name)
    if not m:
        m = bpy.data.materials.new(name)
        m.use_nodes = True
        t = m.node_tree
        v = t.nodes.new('ShaderNodeVertexColor')
        v.layer_name = 'Color'
        v.location = (-480, 240)
        bs = t.nodes.get('Principled BSDF')
        t.links.new(v.outputs[0], bs.inputs[0])
        bs.inputs['Roughness'].default_value = .72
        bs.inputs['Specular IOR Level'].default_value = .12
    mesh.materials[0] = m
    mesh.update()


def section(name, verts, faces, colors, mat):
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(verts, [], faces)
    mesh.materials.append(None)
    mesh.polygons.foreach_set('use_smooth', [True]*len(faces))
    ob = objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(ob)
    paint(ob, mat, colors)
    return ob


def sample(rows, u):
    a = sat(u)*(len(rows)-1)
    i = min(int(a), len(rows)-2)
    return rows[i].lerp(rows[i+1], a-i)


def fringe_color(p, q, u, index, front):
    x, _, z = p
    base = color('ffbdd9').lerp(color('ef91be'), .46*smooth((25-z)/65))
    edge = smooth((abs(q)-.65)/.35)
    side = smooth((x-12)/68)
    shade = (.055+.22*side+.31*edge+.10*sin(index*4.2)
             +.34*smooth((u-.69)/.28)+.28*smooth((u-.88)/.12))
    if index in (0, 1, 2, 3, 5, 9):
        shade += .25
    base = base.lerp(color('aa5388'), sat(shade)*.82)
    base = base.lerp(color('8d3e72'), .55*smooth((abs(q)-.915)/.083))
    if not front:
        return base.lerp(color('a75c90'), .33)
    # 按发束截面分段设置高光，在两端逐渐收细。
    f = q+.09*sin(u*5+index)
    stripe = .18*bell(f+.47, .051)+.09*bell(f-.35, .10)
    groove = .21*bell(f-.62, .057)+.14*bell(f+.65, .035)
    base = base.lerp(color('ac588c'), groove)
    height = 48 - .0038*x*x - .15*x + 3.8*sin(index*5)
    dist = z-height-2*sin(8*f+index)-1.15*cos(f*19)
    width = 4.3+2.5*cos(f*7+index)
    lit = (.20*bell(dist, 11)+.72*smooth((width-abs(dist))/1.6)
           +.25*bell(dist-13, 2.1)*bell(f+.15,.56))
    lit *= (.52+.42*bell(f+.23,.5))*(1-.92*edge)
    lit += .21*bell(z+19+.3*x, 6)*bell(f+.35,.47)
    return base.lerp(color('fff5f9'), sat(lit+stripe)*(1-.36*side))


def layers():
    # 原网格的每个椭圆截面由 24 个采样点组成。
    edges = objects['Waterfall fringe | Ink']
    bpy.data.objects.remove(edges, do_unlink=True)
    lengths = [57,49,33,33,41,25,49,41,57,41]
    for index, length in enumerate(lengths):
        ob = objects['Waterfall fringe | '+('Satin' if index == 0 else 'Peony')]
        start = 0 if index == 0 else 24*sum(lengths[1:index])
        rows = [local(ob, v, BANG) for v in ob.data.vertices[start:start+24*length]]
        assert len(rows) == 24*length
        a, b = rows[::24], rows[12::24]
        depth = [(rows[24*i+6]-rows[24*i+18])/2 for i in range(length)]

        def point(u, q, front=True):
            left, right = sample(a,u), sample(b,u)
            p = left.lerp(right, .5+.5*q)
            # 保留太阳穴两侧刘海的原始弧度。
            angle = acos(-q)*12/pi
            j = min(11, int(angle))
            l, r = (24-j)%24, 23-j
            if not front:
                l, r = j, j+1
            p.y = sample(rows[l::24],u).lerp(sample(rows[r::24],u),angle-j).y
            d = sample(depth,u).length
            p.y += (-1 if front else 1)*d*(.038*cos(q*11+u*4)+.018*sin(17*q))*max(0,1-q*q)
            return p

        verts, faces, colors = [], [], []
        w, n = 96, (length-1)*3
        for i in range(n+1):
            u = i/n
            for j in range(w):
                q = -cos(2*pi*j/w)
                front = j >= w//2
                p = point(u,q,front)
                verts.append(world(p,BANG))
                colors.append(fringe_color(p,q,u,index,front))
                if i<n:
                    k = i*w+j
                    h = i*w+(j+1)%w
                    faces.append((k,h,h+w,k+w))
        faces.extend([tuple(reversed(range(w))),tuple(range(n*w,(n+1)*w))])
        section('Fringe %02d'%index, verts, faces, colors, 'Head | Rose satin')
        if index not in (3,4,6,7,8,9):
            continue
        for part, q0 in enumerate((-.57,.59) if index in (4,8) else (.38,)):
            verts, faces, colors = [], [], []
            for i in range(81):
                t = i/80
                u = .14+t*(.82 if part else .88)
                q = q0+.19*sin(4*t+index)
                p = point(u,q)
                v = point(min(.999,u+.01),q)-point(u-.01,q)
                p.y -= 1.4+1.6*sin(pi*t)
                p += Vector(((-1 if q<0 else 1)*4,-1,-3))*smooth((t-.75)/.25)
                side = Vector((-v.z,0,v.x)).normalized()
                width = (.05+(1.9 if index in (4,8) else 1.35)*sin(pi*t)**.85)
                for j in range(12):
                    a0 = 2*pi*j/12
                    c = cos(a0)
                    vert = p + width*(side*c+Vector((0,.48*sin(a0),0)))
                    verts.append(world(vert,BANG))
                    col = fringe_color(p, q, u, index, True)
                    col = col.lerp(color('fff2f6'), .32*bell(c+.33,.48))
                    colors.append(col.lerp(color('9d447d'), .53*smooth((c-.35)/.62)))
                    if i<80:
                        k,h = 12*i+j,12*i+(j+1)%12
                        faces.append((k,h,h+12,k+12))
            faces.extend([tuple(reversed(range(12))),tuple(range(960,972))])
            section('Flyaway %02d.%d'%(index,part), verts,
                    [tuple(reversed(f)) for f in faces], colors,'Head | Silk')
    for suffix in ('Satin','Peony'):
        bpy.data.objects.remove(objects['Waterfall fringe | '+suffix],do_unlink=True)


def shade_face():
    verts, faces = [], []
    for ob in objects:
        if ob.name.startswith(('Fringe ', 'Flyaway ')):
            base = len(verts)
            verts.extend([HEAD.transposed() @ (v.co*1000-H) for v in ob.data.vertices])
            faces.extend([tuple(base+i for i in poly.vertices) for poly in ob.data.polygons])
    tree = BVHTree.FromPolygons(verts, faces)
    rays = [Vector((-.26+.085*i, -1, .43+.1*j)).normalized()
            for i in (-1,0,1) for j in (-1,0,1)]
    ob = objects['Ivory | Ivory']
    inv = ob.matrix_world.inverted()
    colors = []
    for v in ob.data.vertices:
        p = local(ob, v)
        x,y,z = p
        chin = smooth((-z-65)/36)
        p.x *= 1+.075*bell(z+88,11)
        p.z += 3.4*chin**2
        p.y += 1.7*chin**2
        v.co = inv @ world(p)
        c = color('ffe6da')
        shade = .29*smooth((x-10)/59)+.31*smooth((-z-74)/28)
        shade += .2*smooth((y+66)/47)
        shade += .28*bell(x-3,3.4)*bell(z+47,3.6)
        if y < -30 and z > -81:
            blocked = sum(tree.ray_cast(p, r, 70)[0] is not None for r in rays)/len(rays)
            shade += .38*blocked*smooth((z+81)/14)
        c = c.lerp(color('ce819f'), sat(shade)*.82)
        blush = bell(abs(x)-46,20)*bell(z+47,9)
        c = c.lerp(color('ff8e9f'), .34*blush+.16*bell(x,4)*bell(z+43,5))
        c = c.lerp(color('fffaf0'), .63*bell(x+2,2.8)*bell(z+40,3))
        colors.append(c)
    paint(ob, 'Face', colors)


def eyes():
    # 将 V5 的四段下眼线合并重建为一条渐细曲线。
    mesh = objects['Eyelids | Ink'].data
    bm = bmesh.new()
    bm.from_mesh(mesh)
    bm.verts.ensure_lookup_table()
    assert len(bm.verts) == 1548
    bmesh.ops.delete(bm,geom=bm.verts[464:856],context='VERTS')
    bm.to_mesh(mesh)
    bm.free()
    for name in ['Eyelids | Ink','Iris | Ink','Iris | Stardust','Sclera | Velvet']:
        ob = objects[name]
        inv = ob.matrix_world.inverted()
        original = source_colors(ob.data)
        colors = []
        for v in ob.data.vertices:
            p = local(ob,v)
            x,y,z = p
            c = original[v.index]
            if name in ('Iris | Ink','Sclera | Velvet'):
                low = -36.4-.088*(x-28)+max(0,x-49)*.94+max(0,28-x)*2.51
                high = -19.6-.023*(x-40)**2
                f = sat((z-low)/max(1.,high-low))
                bottom = -37.05+10.9*sat((37-x)/13)**2.05+8.4*sat((x-47)/12)**2.35
                delta = bottom-low
                if name.startswith('Iris'):
                    p.z = max(bottom, z+delta*(1-f)**3)
                else:
                    p.z += delta*(1-f)*smooth((60-x)/1.3)
                p.y -= .19*(p.z-z)
                v.co = inv @ world(p)
            if name == 'Eyelids | Ink' and z > -52:
                c = c.lerp(color('7e3659'), .31)
            colors.append(c)
        paint(ob, 'Face | '+name, colors)
    rim = objects['Sclera | Velvet']
    path = [local(rim,v) for v in rim.data.vertices[:61]]
    assert all(a.x < b.x for a,b in zip(path,path[1:]))
    verts, faces, colors = [], [], []
    for i,p in enumerate(path):
        t = i/60
        p = p - Vector((0,.87,0))
        tangent = (path[min(i+1,60)]-path[max(0,i-1)]).normalized()
        side = Vector((0,-1,0)).cross(tangent).normalized()
        depth = tangent.cross(side)
        width = .10+.48*smooth(t/.44)+.53*smooth((t-.72)/.22)
        for j in range(12):
            a = j*pi/6
            verts.append(world(p+width*(side*cos(a)+depth*sin(a))))
            colors.append(color('dc998e').lerp(color('773957'),smooth(t)))
            if i<60:
                k,h=i*12+j,i*12+(j+1)%12
                faces.append((k,h,h+12,k+12))
    faces.extend([tuple(reversed(range(12))),tuple(range(720,732))])
    section('Lower lid',verts,faces,colors,'Face | Lower lid')


def flowing_hair():
    for label in ['Crown','Seafoam','Fine locks','Underlayer','Heart veil','Seafoam train',
                  'Windward curls','Leeward curls','Crown silk']:
        ob = objects[label+' | Satin']
        original = source_colors(ob.data)
        colors = []
        for v in ob.data.vertices:
            x,y,z = local(ob,v,BANG)
            c = original[v.index]
            c = c.lerp(color('894785'), .24*smooth((x-20)/95)+.16*smooth((-z-5)/77))
            band = bell(z-45+.003*x*x+.17*x, 8)+.51*bell(z+83+.18*x, 7)
            c = c.lerp(color('fff7fa'), .54*band)
            colors.append(c)
        paint(ob, 'Hair | Cascade', colors)


layers()
shade_face()
eyes()
flowing_hair()
OUT.parent.mkdir(parents=True,exist_ok=True)
bpy.context.view_layer.update()
bpy.ops.export_scene.gltf(filepath=str(OUT),export_format='GLB',export_cameras=False,
                          export_lights=False,export_vertex_color='MATERIAL')
