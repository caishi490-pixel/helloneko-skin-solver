# SPDX-License-Identifier: GPL-3.0-or-later
"""为官方昔涟角色的原始材质添加 V6 静态发丝高光和面部浅影。"""
import math
from mathutils import Vector
from mathutils.bvhtree import BVHTree


def enhance(objs, center):
    import toon_render_preview as toon
    # 与已完成归一化、居中的角色网格对齐。此配方只用于指定材质布局。
    mesh = next((o.data for o in objs if '髪' in o.data.materials and '顏' in o.data.materials), None)
    if mesh is None:
        raise ValueError("未找到昔涟的髪和顏材质，请选择原版角色 PMX。")
    hair, face = mesh.materials['髪'], mesh.materials['顏']
    eye = center
    hair_faces = [tuple(f.vertices) for f in mesh.polygons if mesh.materials[f.material_index] == hair]
    hair_tree = BVHTree.FromPolygons([v.co for v in mesh.vertices], hair_faces)

    rays = [Vector((-.26+.085*i,-1,.43+.10*j)).normalized()
            for i in (-1,0,1) for j in (-1,0,1)]
    recipe = dict(bang_shadow=.38, cheek=.29, blush=.29, hair_depth=.41, sheen=.78)


    def smooth(x):
        a = min(1,max(0,x))
        return a*a*(3-2*a)


    def bell(x,w):
        return math.exp(-(x/w)**2)


    def attribute(name, mat, fn):
        layer = mesh.color_attributes.new(name, 'FLOAT_COLOR', 'POINT')
        ids = {v for f in mesh.polygons if mesh.materials[f.material_index]==mat for v in f.vertices}
        for i in ids:
            p = mesh.vertices[i].co
            layer.data[i].color = (*fn(p,(p.x-eye)*1000,(p.z-1.547)*1000),1)
        graph = toon.Graph(mat)
        node = graph.node('VertexColor')
        node.layer_name = name
        return node.outputs[0]


    def tint(p,x,z):
        occlusion = 0
        if z > -55 and p.y < -.22:
            occlusion = sum(hair_tree.ray_cast(p,r,.082)[0] is not None for r in rays)/9
        tone = recipe['bang_shadow']*occlusion*smooth((z+55)/26)
        tone += recipe['cheek']*smooth((x-7)/62)+.29*smooth((-z-52)/27)
        tone += .22*bell(x-2,3.6)*bell(z+21,4)
        blush = recipe['blush']*bell(abs(x)-43,19)*bell(z+19,8)
        return (1-.26*tone,1-.60*tone-.56*blush,1-.40*tone-.34*blush)


    def depth(p,x,z):
        side = smooth((x-7)/86)
        under = smooth((p.y+.24)/.19)
        w = recipe['hair_depth']*(.28+.42*side+.58*under+.28*smooth((22-z)/50))
        return (1-.28*w,1-.71*w,1-.41*w)


    def gloss(p,x,z):
        a = math.atan2(x, -(p.y+.20)*1000)
        offset = 65-0.0037*x*x-.075*x+2.1*math.sin(23*a)
        light = (.19*bell(z-offset,12)+.72*bell(z-offset,5.8))
        light *= (.73+.23*math.cos(31*a))*(1-.35*smooth(x/92))
        light += .20*bell(z+33+.09*x,6)
        return (light,light,light)


    for m,fn in [(face,tint),(hair,depth)]:
        g = toon.Graph(m)
        bs = next(n for n in g.tree.nodes if n.type=='EMISSION' and n.outputs[0].is_linked)
        base = toon.value(bs.inputs[0])
        result = g.mix('MULTIPLY',base,attribute('V6 '+fn.__name__,m,fn))
        if m==hair:
            sheen = attribute('V6 sheen',m,gloss)
            tex = g.tree.nodes['mmd_base_tex'].outputs[0]
            bright = g.ramp(tex, [(0,(0,0,0,1)),(.79,(1,1,1,1))],.105)
            amount = g.mix('ADD',sheen,bright,.36)
            result = g.mix('MIX',result,toon.rgba('fff8fb'),g.math('MULTIPLY',amount,recipe['sheen']))
        g.set(bs.inputs[0],result)
    mesh.update()
    return recipe
