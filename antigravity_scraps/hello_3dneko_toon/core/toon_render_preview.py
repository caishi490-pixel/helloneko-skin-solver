# SPDX-License-Identifier: GPL-3.0-or-later
"""在 Blender 后台用 EEVEE 渲染角色六视图，建议启用 --python-exit-code 1。"""
import argparse
import hashlib
import json
import math
import os
import re
import shlex
import sys
import time
from pathlib import Path

import bpy
import bmesh
import numpy as np  # 由 Blender 自带
from mathutils import Matrix, Vector

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))
from toon_helpers import _find_principled, snap, load_scene_file

VIEWS = dict(front=0, three_quarter_left=-45, three_quarter_right=45,
             side=90, back=180, closeup_face=0)
DEFAULTS = dict(
    resolution=768, samples=16, height=1.8, lens=80., margin=1.09, face_fraction=.25,
    front_yaw=0., sun_azimuth=-34., sun_elevation=38., sun_energy=2.8, sun_angle=6.,
    world_strength=.32, background="e8eaf2", transparent_bg=False,
    outline_mode="inverted_hull", outline_ratio=.00145, outline_color="372c4b",
    bands=3, shadow_threshold=.21, light_threshold=.53, softness=.014,
    shadow_color="b2b3dc", mid_color="e7e4f5", skin_shadow="efcdd4",
    skin_softness=.10, rim_strength=.17, rim_width=.22, rim_color="fff1f9",
    clay_color="eeeae3", clay=False, exposure=0., gamma=1.,
    sculpt=False, soft_face=False, lash_color="58364d", lash_lift=1.,
    ao_strength=.62, ao_radius=.04, save_blend=True,
    sculpt_face_passes=3, sculpt_face_fill=.14,
)
PRESETS = {
    "cyrene_v6": dict(soft_face=True, outline_mode="none", background="e2d9ec", lash_color="593148"),
    "starletter_v6": dict(soft_face=True, outline_mode="none", background="e2d9ec", lash_color="593148", face_fraction=.395),
    "anime_clean": {},
    "anime_soft_face": dict(soft_face=True, outline_mode="none", background="c3c9da"),
    "sculpt_clay": dict(sculpt=True, clay=True, outline_mode="none", background="626c7b",
                        clay_color="e6e4e3", sun_energy=2.3, sun_angle=30.,
                        sun_azimuth=-42., sun_elevation=40., world_strength=.42),
    "anime_warm": dict(shadow_color="c992a1", mid_color="f7e1cf", skin_shadow="ffdbcf",
                       rim_color="ffdfb9", rim_strength=.22, softness=.07,
                       sun_angle=12., outline_color="5a3942", background="f6eee7"),
    "anime_grey_clay": dict(clay=True, clay_color="e1e2e6", shadow_color="8991a4",
                            mid_color="c3c9d2", skin_shadow="bac0ce", outline_color="303542", outline_ratio=.002,
                            rim_strength=.1, background="f6f6f8"),
}
COLORS = {k for k in DEFAULTS if k.endswith("_color")} | {"background", "skin_shadow"}
SKIN = re.compile("face|skin|head|脸|脸部|肤|顏|颜|肌|顔|膚|臉", re.I)
PORTRAIT = re.compile(r"(?<![a-z])(?:face|head|eye(?:s|white|light|ball)?|iris|sclera|"
                      r"pupil|mouth|lips?)(?![a-z])|顔|顏|颜|脸|臉|眼|目|口|舌|齿", re.I)
LASH = re.compile(r"lash|brow|eyeliner|眉|睫", re.I)
EYE_SHADE = re.compile(r"^(?:eye[ _.\-]*shadow|目影|眼影)(?:[._ ]\d+)?$", re.I)
FACE_SURFACE = re.compile(r"^(?:face|顔|顏|颜|脸|臉)(?:[._ +\-]|\d)*$", re.I)


def portrait_role(name):
    if EYE_SHADE.search(name):
        return "eye_shadow"
    if LASH.search(name):
        return "lashes"
    if PORTRAIT.search(name):
        return "face"
    return "body"


def parse_args():
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--input", type=Path)
    g.add_argument("--demo", choices=("clay", "color"))
    p.add_argument("--output-dir", required=True, type=Path)
    p.add_argument("--preset", choices=PRESETS, default="anime_clean")
    p.add_argument("--preset-file", type=Path)
    for k, v in DEFAULTS.items():
        kw = dict(action=argparse.BooleanOptionalAction) if type(v) is bool else dict(type=type(v))
        p.add_argument("--" + k.replace("_", "-"), **kw)
    a = p.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])
    cfg = DEFAULTS | PRESETS[a.preset]
    if a.preset_file:
        extra = json.loads(a.preset_file.read_text(encoding="utf-8-sig"))
        if not isinstance(extra, dict) or extra.keys() - DEFAULTS.keys():
            p.error("预设文件应为单层 JSON 对象，键名使用已定义的下划线参数名")
        cfg.update(extra)
    for k, v in DEFAULTS.items():
        value = getattr(a, k)
        if value is not None:
            cfg[k] = value
        val = cfg[k]
        if type(v) is float and type(val) in (float, int) and math.isfinite(val):
            cfg[k] = float(val)
        elif type(val) is not type(v) or type(val) is float:
            p.error("参数类型错误或数值无效，参数名为 " + k)
        if k in COLORS and not re.fullmatch("[0-9a-fA-F]{6}", val):
            p.error(k + " 应为六位 sRGB 十六进制色值")
    if cfg["outline_mode"] not in ("inverted_hull", "freestyle", "none"):
        p.error("描边模式仅支持 inverted_hull、freestyle 或 none")
    if not (32 <= cfg["resolution"] <= 8192 and 1 <= cfg["samples"] <= 4096
            and 70 <= cfg["lens"] <= 85 and .01 <= cfg["height"] <= 100
            and 1 <= cfg["margin"] <= 3 and .05 <= cfg["face_fraction"] <= 1
            and 0 <= cfg["outline_ratio"] <= .05 and cfg["bands"] in (2, 3)
            and 0 < cfg["shadow_threshold"] < cfg["light_threshold"] < 1
            and 0 <= cfg["softness"] < 1 and 0 <= cfg["skin_softness"] < 1
            and 0 < cfg["rim_width"] <= 1 and 0 <= cfg["sun_angle"] <= 180
            and 0 <= cfg["lash_lift"] <= 1 and 0 <= cfg["ao_strength"] <= 1
            and 0 < cfg["ao_radius"] <= 1
            and 0 <= cfg["sculpt_face_passes"] <= 12 and 0 <= cfg["sculpt_face_fill"] <= 1
            and 0 < cfg["gamma"] <= 5 and -32 <= cfg["exposure"] <= 32
            and min(cfg["rim_strength"], cfg["sun_energy"], cfg["world_strength"]) >= 0):
        p.error("参数超出范围，请检查尺寸、焦距、灯光及明暗阈值。")
    return a, cfg


def rgba(code):
    def linear(n):
        x = n / 255
        return x / 12.92 if x <= .04045 else ((x + .055) / 1.055) ** 2.4
    return (*map(linear, bytes.fromhex(code)), 1.)


def material(name):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    return m


def demo(color):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    ops = bpy.ops.mesh
    ops.primitive_uv_sphere_add(segments=64, ring_count=32, radius=.43, location=(0, 0, 1.47))
    head = bpy.context.object
    bpy.ops.object.shade_smooth()
    ops.primitive_cone_add(vertices=64, radius1=.55, radius2=.14, depth=1.17, location=(0, 0, .585))
    coat = bpy.context.object
    ops.primitive_plane_add(size=.64, rotation=(math.pi/2, 0, -.2), location=(.45, -.29, .88))
    card = bpy.context.object
    lace = material("Veil")
    card.data.materials.append(lace)
    bs = _find_principled(lace)
    bs.inputs["Alpha"].default_value = .42
    bs.inputs["Base Color"].default_value = rgba("9b74b9" if color else "ededed")
    if color:
        face = material("Face")
        head.data.materials.append(face)
        _find_principled(face).inputs["Base Color"].default_value = rgba("ffdab7")
        m = material("Check")
        coat.data.materials.append(m)
        image = bpy.data.images.new("Plaid", 64, 64, alpha=True)
        image.pixels[:] = [c for i in range(4096) for c in
                           rgba("764d9f" if (i//8 + i//512) % 2 else "ec80a7")]
        tex = m.node_tree.nodes.new("ShaderNodeTexImage")
        tex.image = image
        m.node_tree.links.new(tex.outputs[0], _find_principled(m).inputs["Base Color"])
        ops.primitive_uv_sphere_add(radius=.085, location=(-.23, -.39, 1.51))
        lamp = material("Glow")
        bpy.context.object.data.materials.append(lamp)
        t = lamp.node_tree
        t.links.new(t.nodes.new("ShaderNodeEmission").outputs[0],
                    next(n for n in t.nodes if n.type == "OUTPUT_MATERIAL").inputs[0])


def load_asset(a):
    if a.demo:
        demo(a.demo == "color")
    elif a.input.suffix.lower() == ".pmx":
        if not any(n.split(".")[-1] == "mmd_tools" for n in bpy.context.preferences.addons.keys()
                   ) or "import_model" not in dir(bpy.ops.mmd_tools):
            raise RuntimeError("导入 PMX 需启用 MMD Tools，也可先导出为 .blend 或 .glb。")
        # 恢复出厂设置会卸载当前用户启用的扩展。
        bpy.ops.wm.read_homefile(use_empty=True)
        status = bpy.ops.mmd_tools.import_model(filepath=str(a.input.resolve()),
                                                types={"MESH", "ARMATURE"}, log_level="ERROR")
        if "FINISHED" not in status:
            raise RuntimeError("MMD Tools 导入 PMX 失败")
    else:
        load_scene_file(a.input.resolve())


def normalized_meshes(height):
    # 先生成应用修改器的静态网格，再移除原有动画、相机和灯光。
    graph = bpy.context.evaluated_depsgraph_get()
    scene = bpy.data.scenes.new("Toon")
    objs = []
    for ob in bpy.context.view_layer.objects:
        if ob.type != "MESH" or ob.hide_render or not ob.visible_get():
            continue
        ev = ob.evaluated_get(graph)
        if not ev.data.polygons:
            continue
        data = bpy.data.meshes.new_from_object(ev, preserve_all_data_layers=True, depsgraph=graph)
        for i, slot in enumerate(ob.material_slots):
            if slot.link == "OBJECT" and i < len(data.materials):
                data.materials[i] = slot.material
        hidden = set()
        for i, m in enumerate(data.materials):
            if m and m.use_nodes:
                shader = m.node_tree.nodes.get("mmd_shader")
                if shader and value(shader.inputs["Alpha"]) == 0:
                    hidden.add(i)
        if hidden:
            bm = bmesh.new()
            bm.from_mesh(data)
            bmesh.ops.delete(bm, geom=[f for f in bm.faces if f.material_index in hidden], context="FACES")
            bm.to_mesh(data)
            bm.free()
            if not data.polygons:
                continue
        data.transform(ev.matrix_world)
        if ev.matrix_world.to_3x3().determinant() < 0:
            data.flip_normals()
        obj = bpy.data.objects.new(ob.name + "_toon", data)
        scene.collection.objects.link(obj)
        objs.append(obj)
    if not objs:
        raise ValueError("没有可见的多边形网格")
    bpy.context.window.scene = scene
    bpy.context.view_layer.update()
    def coords(obj):
        v = np.empty(len(obj.data.vertices)*3, dtype=np.float32)
        obj.data.vertices.foreach_get("co", v)
        return v.reshape(-1, 3)
    points = np.concatenate([coords(o) for o in objs])
    lo, hi = points.min(axis=0), points.max(axis=0)
    if not np.isfinite(points).all() or hi[2] <= lo[2]:
        raise ValueError("可见网格的包围盒异常或高度为零")
    origin = (lo + hi) / 2
    origin[2] = lo[2]
    scale = float(height / (hi[2] - lo[2]))
    matrix = Matrix.Scale(scale, 4) @ Matrix.Translation(-Vector(origin))
    for obj in objs:
        obj.data.transform(matrix)
        obj.data.update()
    return scene, objs, (points - origin)*scale


def value(socket):
    if socket.is_linked:
        return socket.links[0].from_socket
    x = socket.default_value
    return tuple(x) if hasattr(x, "__len__") else x


class Graph:
    def __init__(self, m):
        self.tree = m.node_tree
        self.output = next(n for n in self.tree.nodes if n.type == "OUTPUT_MATERIAL"
                           and n.is_active_output and n.target in {"ALL", "EEVEE"})

    def set(self, socket, x):
        if isinstance(x, bpy.types.NodeSocket):
            self.tree.links.new(x, socket)
        else:
            socket.default_value = x

    def node(self, name, *args):
        n = self.tree.nodes.new("ShaderNode" + name)
        for i, x in enumerate(args):
            self.set(n.inputs[i], x)
        return n

    def mix(self, op, a, b, fac=1.):
        n = self.node("MixRGB", fac, a, b)
        n.blend_type = op
        return n.outputs[0]

    def math(self, op, a, b):
        n = self.node("Math", a, b)
        n.operation = op
        return n.outputs[0]

    def ramp(self, source, stops, soft):
        n = self.node("ValToRGB", source)
        r = n.color_ramp
        r.interpolation = "LINEAR" if soft else "CONSTANT"
        r.elements.remove(r.elements[1])
        prev = stops[0][1]
        r.elements[0].color = prev
        for x, color in stops[1:]:
            if soft:
                r.elements.new(x-soft/2).color = prev
            r.elements.new(x+soft/2).color = color
            prev = color
        return n.outputs[0]


def blend(m):
    if hasattr(m, "surface_render_method"):
        m.surface_render_method = "BLENDED"
    else:
        m.blend_method = "BLEND"
        m.shadow_method = "HASHED"


def texture_alpha(image, cache):
    if image not in cache:
        if image.depth in (32, 64, 128) and image.alpha_mode != "NONE":
            pixels = np.empty(len(image.pixels), dtype=np.float32)
            image.pixels.foreach_get(pixels)
            cache[image] = bool((pixels[3::4] < .9999).any())
        else:
            cache[image] = False
    return cache[image]


def smooth_mmd_face(mesh, passes):
    # 仅在面部皮肤内平滑 PMX 法线，避免影响虹膜和睫毛。
    if not passes or not mesh.has_custom_normals:
        return 0
    slots = {i for i, m in enumerate(mesh.materials)
             if m and FACE_SURFACE.fullmatch(m.name) and m.use_nodes
             and m.node_tree.nodes.get("mmd_shader")}
    if not slots:
        return 0
    faces = [p for p in mesh.polygons if p.material_index in slots and p.use_smooth]
    if not faces:
        return 0
    loops = np.array([i for p in faces for i in p.loop_indices])
    ids = np.array([mesh.loops[i].vertex_index for i in loops])
    edges = np.array([edge for p in faces for edge in p.edge_keys])
    src, dst = np.unique(edges, axis=0).T
    normals = np.empty((len(mesh.vertices), 3), dtype=np.float32)
    mesh.vertices.foreach_get("normal", normals.ravel())
    for _ in range(passes):
        adjacent = np.zeros_like(normals)
        np.add.at(adjacent, src, normals[dst])
        np.add.at(adjacent, dst, normals[src])
        normals += adjacent / np.maximum(np.linalg.norm(adjacent, axis=1, keepdims=True), 1e-8)
        normals /= np.maximum(np.linalg.norm(normals, axis=1, keepdims=True), 1e-8)
    result = np.empty((len(mesh.loops), 3), dtype=np.float32)
    mesh.corner_normals.foreach_get("vector", result.ravel())
    result[loops] = normals[ids]
    mesh.normals_split_custom_set(result.tolist())
    mesh.update()
    return len(faces)


def sculpt_shader(g, cfg, face):
    ao = g.node("AmbientOcclusion")
    ao.inputs["Distance"].default_value = cfg["height"] * cfg["ao_radius"]
    ao.label = "接触阴影"
    tint = g.mix("MULTIPLY", rgba(cfg["clay_color"]), ao.outputs["Color"], cfg["ao_strength"])
    bs = g.node("BsdfPrincipled", tint)
    bs.inputs["Roughness"].default_value = .68
    bs.inputs["Specular IOR Level"].default_value = .18
    if face:
        bs.inputs["Emission Color"].default_value = rgba(cfg["clay_color"])
        bs.inputs["Emission Strength"].default_value = cfg["sculpt_face_fill"]
    return bs.outputs[0]


def convert(m, cfg, cache):
    color, alpha = tuple(m.diffuse_color), m.diffuse_color[3]
    had_nodes = m.use_nodes
    m.use_nodes = True
    g = Graph(m)
    surface = g.output.inputs["Surface"]
    source = surface.links[0].from_node if surface.is_linked else None
    skin = bool(SKIN.search(m.name))
    info = dict(name=m.name, skin=skin, transparent=False, emission=False, pure=False)
    role = info["role"] = portrait_role(m.name)
    if cfg["soft_face"] and role == "eye_shadow":
        g.set(surface, g.node("BsdfTransparent").outputs[0])
        blend(m)
        info.update(transparent=True, treatment="hide_eye_overlay")
        return info
    if source and source.type in ("EMISSION", "BSDF_TRANSPARENT"):
        info.update(pure=True, emission=source.type == "EMISSION", transparent=source.type != "EMISSION")
        return info
    # 保留混合和相加节点中的透明与自发光分支。
    target = surface
    if source and source.type in ("MIX_SHADER", "ADD_SHADER"):
        info["transparent"] = any(n.type == "BSDF_TRANSPARENT" for n in g.tree.nodes)
        info["emission"] = any(n.type == "EMISSION" for n in g.tree.nodes)
        for s in source.inputs:
            if s.is_linked and s.links[0].from_node.type in ("BSDF_PRINCIPLED", "BSDF_DIFFUSE"):
                target, source = s, s.links[0].from_node
                break
    emission = normal = None
    if source and source.name == "mmd_shader":
        tex = g.tree.nodes.get("mmd_base_tex")
        alpha = value(source.inputs["Alpha"])
        color = value(source.inputs["Diffuse Color"])
        if tex and tex.image:
            if not tex.image.size[0]:
                raise RuntimeError("缺少 MMD 贴图 " + tex.image.name)
            color = value(source.inputs["Base Tex"])
            info["texture"] = tex.image.name
            if texture_alpha(tex.image, cache):
                alpha = g.math("MULTIPLY", alpha, tex.outputs["Alpha"])
        m.use_backface_culling = not bool(value(source.inputs["Double Sided"]))
    elif had_nodes and source and source.type in ("BSDF_PRINCIPLED", "BSDF_DIFFUSE"):
        ins = source.inputs
        color = value(ins[0])
        if ins["Normal"].is_linked:
            normal = value(ins["Normal"])
        if "Alpha" in ins:
            alpha = value(ins["Alpha"])
            tint = value(ins["Emission Color"])
            power = value(ins["Emission Strength"])
            if power != 0 and (not isinstance(tint, tuple) or any(tint[:3])):
                emission = g.node("Emission", tint, power).outputs[0]
                info["emission"] = True
                info["pure"] = isinstance(color, tuple) and not any(color[:3])
    elif had_nodes and source:
        info.update(unsupported=source.type, transparent=True)
        return info
    if cfg["clay"] or (isinstance(color, tuple) and all(abs(x-.8) < 1e-6 for x in color[:3])):
        color = rgba(cfg["clay_color"])
    if alpha != 1. or info["transparent"]:
        info["transparent"] = True
        blend(m)
    if cfg["sculpt"]:
        out = sculpt_shader(g, cfg, FACE_SURFACE.fullmatch(m.name))
        info["treatment"] = "sculpt"
    elif cfg["soft_face"] and role in ("face", "lashes"):
        if role == "lashes":
            color = g.mix("SCREEN", color, rgba(cfg["lash_color"]), cfg["lash_lift"])
        out = g.node("Emission", color).outputs[0]
        info["treatment"] = "unlit"
    else:
        out = cel_shader(g, cfg, color, normal, skin)
        info["treatment"] = "cel"
    if emission is not None and not cfg["sculpt"]:
        out = emission if info["pure"] else g.node("AddShader", out, emission).outputs[0]
    if alpha != 1.:
        out = g.node("MixShader", alpha, g.node("BsdfTransparent").outputs[0], out).outputs[0]
    g.set(target, out)
    return info


def cel_shader(g, cfg, color, normal, skin):
    diffuse = g.node("BsdfDiffuse", (1., 1., 1., 1.))
    if normal is not None:
        g.set(diffuse.inputs["Normal"], normal)
    light = g.node("ShaderToRGB", diffuse.outputs[0]).outputs[0]
    soft = max(cfg["softness"], cfg["skin_softness"] if skin else 0.)
    t, u = cfg["shadow_threshold"], cfg["light_threshold"]
    stops = [(0., rgba(cfg["skin_shadow" if skin else "shadow_color"]))]
    if cfg["bands"] == 3:
        stops.append((t, rgba(cfg["mid_color"]) if not skin else
                      tuple(.42*c+.58 for c in stops[0][1])))
    stops.append((u if cfg["bands"] == 3 else t, (1.,)*4))
    steps = g.ramp(light, stops, min(soft, t, 1-u, u-t))
    shaded = g.mix("MULTIPLY", color, steps)
    facing = g.node("LayerWeight", .5).outputs["Facing"]
    edge = g.ramp(facing, [(0., (0., 0., 0., 1.)), (1-cfg["rim_width"]/2, rgba(cfg["rim_color"]))],
                  cfg["rim_width"])
    return g.node("Emission", g.mix("ADD", shaded, edge, cfg["rim_strength"])).outputs[0]


def limit_hulls(objs, thickness):
    graph = bpy.context.evaluated_depsgraph_get()
    replacements = []
    for obj in objs:
        if not obj.modifiers:
            continue
        mesh = bpy.data.meshes.new_from_object(obj.evaluated_get(graph))
        count = len(obj.data.vertices)
        if len(mesh.vertices) != 2*count:
            raise RuntimeError("实体化后的网格拓扑异常")
        p = np.empty(6*count, dtype=np.float32)
        mesh.vertices.foreach_get("co", p)
        # 薄褶皱可能在等距偏移后穿出表面，需要额外限制厚度。
        original, shell = p.reshape(2, count, 3)
        delta = shell-original
        distance = np.linalg.norm(delta, axis=1, keepdims=True)
        shell[:] = original + delta * np.minimum(1., 1.35*thickness / np.maximum(distance, 1e-9))
        mesh.vertices.foreach_set("co", p)
        mesh.update()
        replacements.append((obj, mesh))
    for obj, mesh in replacements:
        obj.modifiers.clear()
        obj.data = mesh


def style(scene, objs, cfg):
    ink = material("Toon Ink")
    ink.use_backface_culling = True
    g = Graph(ink)
    shadow = g.node("LightPath").outputs["Is Shadow Ray"]
    stroke = g.node("Emission", rgba(cfg["outline_color"])).outputs[0]
    g.set(g.output.inputs[0], g.node("MixShader", shadow, stroke,
                                   g.node("BsdfTransparent").outputs[0]).outputs[0])
    clear = material("Toon Skip")
    g = Graph(clear)
    g.set(g.output.inputs[0], g.node("BsdfTransparent").outputs[0])
    blend(clear)
    plain = material("Toon Ivory")
    _find_principled(plain).inputs[0].default_value = rgba(cfg["clay_color"])
    cache, stats = {}, {}
    mode = cfg["outline_mode"]
    if mode == "freestyle":
        if not bpy.app.build_options.freestyle:
            raise RuntimeError("此 Blender 版本未包含 Freestyle")
        scene.render.use_freestyle = True
        layer = scene.view_layers[0]
        lines = layer.freestyle_settings.linesets
        line = lines[0] if lines else lines.new("Contour")
        line.select_crease = False
        line.linestyle.color = rgba(cfg["outline_color"])[:3]
        line.linestyle.thickness = max(.1, cfg["resolution"] * cfg["outline_ratio"])
    for ob in objs:
        slots = ob.data.materials
        if not slots:
            slots.append(plain)
        masks = []
        for i in range(len(slots)):
            if slots[i] is None:
                slots[i] = plain
            mat = slots[i]
            if mat not in stats:
                stats[mat] = convert(mat, cfg, cache)
            item = stats[mat]
            masks.append(clear if item["transparent"] or item["pure"] else ink)
        if mode != "inverted_hull" or ink not in masks or not cfg["outline_ratio"]:
            continue
        # 逐槽映射描边材质，跳过蕾丝与自发光面。
        mod = ob.modifiers.new("Toon Hull", "SOLIDIFY")
        mod.material_offset = len(slots)
        for m in masks:
            slots.append(m)
        mod.use_rim = False
        mod.use_flip_normals = True
        mod.use_even_offset = True
        mod.offset = -1.
        mod.thickness = -cfg["outline_ratio"] * cfg["height"]
        mod.thickness_clamp = .65
        mod.use_thickness_angle_clamp = True
    if mode == "inverted_hull":
        limit_hulls(objs, cfg["outline_ratio"] * cfg["height"])
    return list(stats.values())


def setup_studio(scene, cfg):
    for engine in ("BLENDER_EEVEE_NEXT", "BLENDER_EEVEE"):
        try:
            scene.render.engine = engine
            break
        except TypeError:
            continue
    else:
        raise RuntimeError("无法使用 EEVEE 渲染器")
    scene.render.resolution_percentage = 100
    scene.render.resolution_x = scene.render.resolution_y = cfg["resolution"]
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA"
    scene.render.image_settings.color_depth = "8"
    scene.render.film_transparent = cfg["transparent_bg"]
    scene.render.dither_intensity = 0.
    scene.render.use_motion_blur = False
    scene.eevee.taa_render_samples = cfg["samples"]
    view = scene.view_settings
    view.view_transform = "Standard"
    view.look = "None"
    view.exposure, view.gamma = cfg["exposure"], cfg["gamma"]
    world = scene.world = bpy.data.worlds.new("Soft sky")
    world.use_nodes = True
    t = world.node_tree
    bg = next(n for n in t.nodes if n.type == "BACKGROUND")
    path = t.nodes.new("ShaderNodeLightPath")
    bg.inputs[0].default_value = rgba(cfg["background"])
    power = t.nodes.new("ShaderNodeMath")
    power.operation = "MULTIPLY_ADD"
    t.links.new(path.outputs["Is Camera Ray"], power.inputs[0])
    power.inputs[1].default_value = 1 - cfg["world_strength"]
    power.inputs[2].default_value = cfg["world_strength"]
    t.links.new(power.outputs[0], bg.inputs[1])
    h = cfg["height"]
    for label, az, el, energy, angle in [
        ("Key", cfg["sun_azimuth"], cfg["sun_elevation"], cfg["sun_energy"], cfg["sun_angle"]),
        ("Fill", 55, 20, cfg["world_strength"], 40),
        ("Edge", 155, 35, cfg["world_strength"]*1.6, 22),
    ]:
        data = bpy.data.lights.new(label, "SUN")
        data.energy, data.angle = energy, math.radians(angle)
        if hasattr(data, "use_shadow_jitter"):
            data.use_shadow_jitter = False
        data.use_shadow = label == "Key" and not cfg["sculpt"]
        sun = bpy.data.objects.new(label, data)
        scene.collection.objects.link(sun)
        a, e = map(math.radians, (az, el))
        sun.rotation_euler = Vector((-math.sin(a)*math.cos(e), math.cos(a)*math.cos(e),
                                     -math.sin(e))).to_track_quat("-Z", "Y").to_euler()
    cam = bpy.data.objects.new("Portrait", bpy.data.cameras.new("Portrait"))
    scene.collection.objects.link(cam)
    scene.camera = cam
    cam.data.clip_start, cam.data.clip_end = h*.001, h*1000
    return cam


def eye_anchor(objs, height):
    # PMX 通常按材质区分眼睛，GLB 也可按物体区分。
    matches = []
    pattern = re.compile(r"^(iris|sclera|eyelids?|eyeball|白目|目|目光|眉睫|瞳|眼球)"
                         r"(?=\d|[._|-]|\s*\||$)", re.I)
    for ob in objs:
        data = ob.data
        if pattern.search(ob.name):
            matches.extend(tuple(v.co) for v in data.vertices)
            continue
        slots = {i for i, m in enumerate(data.materials) if m and pattern.search(m.name)}
        if slots:
            ids = {v for f in data.polygons if f.material_index in slots for v in f.vertices}
            matches.extend(tuple(data.vertices[i].co) for i in ids)
    if not matches:
        return None
    xyz = np.array(matches)
    lo, hi = xyz.min(axis=0), xyz.max(axis=0)
    width = float(np.linalg.norm((hi-lo)[:2]))
    if lo[2] < height*.5 or width > height*.4 or width < height*.015:
        return None
    return (lo+hi)/2, width


def frame(points, name, cfg, eyes=None):
    a = math.radians(VIEWS[name]+cfg["front_yaw"])
    eye = np.array([math.sin(a), -math.cos(a), 0.])
    right = np.array([math.cos(a), math.sin(a), 0.])
    height = cfg["height"]
    center = np.array([0., 0., height/2])
    if name == "closeup_face":
        span = height*cfg["face_fraction"]
        if eyes is not None:
            center, width = eyes
            span = max(span, width*2.55)
            center = center + np.array([0., 0., .07*span])
            return Vector(center+eye*span*cfg["margin"]*cfg["lens"]/36), Vector(center)
        top = points[points[:, 2] >= height-span]
        center[:2] = np.median(top[:, :2], axis=0)
        center[2] = height-span/2
        # 排除远离头部的发梢，防止特写构图过宽。
        delta = top-center
        points = top[np.abs(delta @ right) <= span*.5]
        if not len(points):
            points = top
    q = points-center
    extent = np.maximum(np.abs(q @ right), np.abs(q[:, 2]))
    if name == "closeup_face":
        extent = np.maximum(extent, span/2)
    distance = float(np.max(q @ eye + cfg["margin"]*extent*cfg["lens"]/18))
    return Vector(center+eye*distance), Vector(center)


def check_image(path, w, h):
    im = bpy.data.images.load(str(path), check_existing=False)
    try:
        if tuple(im.size) != (w, h):
            raise ValueError("图片尺寸不符 " + path.name)
        px = np.empty(w*h*4, dtype=np.float32)
        im.pixels.foreach_get(px)
        px = px.reshape(h, w, 4)
        variance = float(px[:, :, :3].astype(np.float64).var(axis=(0, 1)).mean())
        if not variance > 1e-12 or not px[:, :, 3].any():
            raise ValueError("渲染图为空或纯色 " + path.name)
        return px, variance
    finally:
        bpy.data.images.remove(im)


def sheet(folder, size):
    path = folder/"contact_sheet.png"
    try:
        from PIL import Image
    except ImportError:
        method = "blender_pixels"
        pixels = np.empty((size*3, size*2, 4), dtype=np.float32)
        for i, k in enumerate(VIEWS):
            y, x = (2-i//2)*size, i%2*size
            pixels[y:y+size, x:x+size] = check_image(folder/(k+".png"), size, size)[0]
        im = bpy.data.images.new("Sheet", size*2, size*3, alpha=True)
        im.pixels.foreach_set(pixels.ravel())
        im.file_format = "PNG"
        im.filepath_raw = str(path)
        im.save()
        bpy.data.images.remove(im)
    else:
        method = "pillow"
        canvas = Image.new("RGBA", (size*2, size*3))
        for i, k in enumerate(VIEWS):
            with Image.open(folder/(k+".png")) as im:
                canvas.paste(im, (i%2*size, i//2*size))
        canvas.save(path)
    return dict(path=path.name, method=method, variance=check_image(path, size*2, size*3)[1])


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1048576), b""):
            h.update(block)
    return h.hexdigest()


def command(a, cfg):
    tokens = ["blender", "-b", "--disable-autoexec", "--python-exit-code", "1",
              "--python", "core/toon_render_preview.py", "--",
              "--preset", a.preset, "--output-dir", "toon_replay"]
    tokens += ["--demo", a.demo] if a.demo else ["--input", a.input.name]
    base = DEFAULTS | PRESETS[a.preset]
    for k, v in cfg.items():
        if v == base[k]:
            continue
        key = k.replace("_", "-")
        if type(v) is bool:
            tokens.append(("--" if v else "--no-")+key)
        else:
            tokens.extend(["--"+key, str(v)])
    if sys.platform != "win32":
        return shlex.join(tokens)
    def quote(x):
        return "'" + x.replace("'", "''") + "'"
    exe = Path(bpy.app.binary_path)
    programs = Path(os.environ["ProgramFiles"])
    runner = "& 'blender'"
    if exe.is_relative_to(programs):
        runner = "& (Join-Path $env:ProgramFiles " + quote(exe.relative_to(programs).as_posix()) + ")"
    argv = [quote(x) for x in tokens[1:]]
    if a.input:
        path = a.input.resolve()
        if path.is_relative_to(Path.cwd()):
            argv[tokens.index("--input")] = quote(path.relative_to(Path.cwd()).as_posix())
        elif path.is_relative_to(Path.home()/"Downloads"):
            depth = len(path.relative_to(Path.home()).parts)-2
            pattern = "Downloads/" + "*/"*depth + path.name
            argv[tokens.index("--input")] = (
                "(Get-ChildItem -File -Path (Join-Path $HOME " + quote(pattern)
                + ") | Where-Object { (Get-FileHash -LiteralPath "
                + "$_.FullName).Hash -eq " + quote(digest(path))
                + " } | Select-Object -First 1 -ExpandProperty FullName)")
    return runner + " " + " ".join(argv)


def save_preview(scene, cfg, views, dest):
    # 工程仅保存静态预览场景，源文件保持不变。
    for other in list(bpy.data.scenes):
        if other != scene:
            bpy.data.scenes.remove(other)
    bpy.ops.outliner.orphans_purge(do_recursive=True)
    cam = scene.camera
    for name, pose in views.items():
        ob = cam if name == "front" else bpy.data.objects.new(name, cam.data)
        if ob != cam:
            scene.collection.objects.link(ob)
        ob.name = name
        ob.location = pose["position"]
        ob.rotation_euler = (Vector(pose["target"])-ob.location).to_track_quat("-Z", "Y").to_euler()
    scene.render.filepath = "//Preview/"
    for screen in bpy.data.screens:
        for area in screen.areas:
            if area.type != "VIEW_3D":
                continue
            space = area.spaces.active
            space.overlay.show_overlays = False
            space.shading.type = "RENDERED"
            space.shading.use_scene_world_render = True
            space.shading.use_scene_lights_render = True
            space.region_3d.view_rotation = cam.rotation_euler.to_quaternion()
            space.region_3d.view_location = Vector(views["front"]["target"])
            space.region_3d.view_distance = max(cfg["height"]*1.9, cam.location.length*.72)
            space.region_3d.view_perspective = "ORTHO"
    bpy.context.view_layer.update()
    bpy.ops.file.pack_all()
    images = [im for im in bpy.data.images if im.source == "FILE"]
    missing = [im.name for im in images if not im.packed_file]
    if missing:
        raise RuntimeError("以下贴图尚未打包 " + ", ".join(missing))
    if "FINISHED" not in bpy.ops.wm.save_as_mainfile(filepath=str(dest), compress=True):
        raise RuntimeError("预览工程保存失败")
    return dict(path=dest.name, packed_images=len(images), cameras=list(views), static=True)


def main():
    a, cfg = parse_args()
    folder = a.output_dir.resolve()
    folder.mkdir(parents=True, exist_ok=True)
    src = a.input or Path(__file__)
    dest = folder / (a.preset + ".blend")
    if cfg["save_blend"] and dest.resolve() == src.resolve():
        raise ValueError("请更换输出目录，避免覆盖原工程")
    manifest = dict(blender=bpy.app.version_string, preset=a.preset, parameters=cfg,
                    input=a.input.name if a.input else "demo:"+a.demo,
                    sha256=digest(src), script_sha256=digest(Path(__file__)),
                    reproduce=command(a, cfg), views={})
    load_asset(a)
    scene, objs, points = normalized_meshes(cfg["height"])
    if cfg["sculpt"]:
        manifest["smoothed_face_polygons"] = sum(
            smooth_mmd_face(ob.data, cfg["sculpt_face_passes"]) for ob in objs)
    cam = setup_studio(scene, cfg)
    eyes = eye_anchor(objs, cfg["height"]) if cfg["sculpt"] or cfg["soft_face"] else None
    manifest["face_framing"] = "eyes" if eyes else "upper_bounds"
    manifest.update(engine=scene.render.engine, materials=style(scene, objs, cfg),
                    angles=VIEWS, outline_thickness=0. if cfg["outline_mode"] == "none"
                    else cfg["height"]*cfg["outline_ratio"],
                    blend_method="BLENDED" if hasattr(bpy.types.Material, "surface_render_method") or bpy.app.version >= (4, 2, 0) else "BLEND",
                    sample_dither=scene.render.dither_intensity, blender_build=bpy.app.build_hash.decode(),
                    film_transparent=scene.render.film_transparent,
                    meshes=len(objs), vertices=len(points), view_transform="Standard", look="None")
    if a.preset == "cyrene_v6":
        from cyrene_v6 import enhance
        if not eyes:
            raise ValueError("未找到昔涟眼部，请选择原始角色 PMX 或改用柔和面部预设。")
        manifest["portrait"] = enhance(objs, eyes[0][0])
    n = cfg["resolution"]
    for name in VIEWS:
        start = time.perf_counter()
        pos, target = frame(points, name, cfg, eyes)
        file = folder/(name+".png")
        snap(scene, cam, pos, target, cfg["lens"], file)
        variance = check_image(file, n, n)[1]
        manifest["views"][name] = dict(path=file.name, seconds=time.perf_counter()-start,
                                       position=list(pos), target=list(target), variance=variance)
    start = time.perf_counter()
    manifest["contact_sheet"] = sheet(folder, n)
    manifest["contact_sheet"]["seconds"] = time.perf_counter()-start
    if cfg["save_blend"]:
        manifest["project"] = save_preview(scene, cfg, manifest["views"], dest)
    (folder/"render_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2),
                                               encoding="utf-8")
    print("三渲二预览完成", scene.render.engine, folder.name)


if __name__ == "__main__":
    main()
