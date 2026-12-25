# SPDX-License-Identifier: GPL-3.0-or-later
"""从仓库的 Blender 子进程脚本提取预览所需的三个函数。"""
import bpy
from mathutils import Vector


def _find_principled(mat):
    if not mat or not mat.use_nodes:
        return None
    return next((n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)


def snap(scene, cam, pos, tgt, lens, out_png):
    bpy.context.view_layer.update()
    cam.data.lens = lens
    cam.location = Vector(pos)
    cam.rotation_euler = (Vector(tgt) - Vector(pos)).to_track_quat("-Z", "Y").to_euler()
    scene.render.filepath = str(out_png)
    bpy.ops.render.render(write_still=True)


def load_scene_file(filepath):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    fp = str(filepath)
    low = fp.lower()
    if low.endswith(".blend"):
        bpy.ops.wm.open_mainfile(filepath=fp)
    elif low.endswith(".glb") or low.endswith(".gltf"):
        bpy.ops.import_scene.gltf(filepath=fp)
    elif low.endswith(".fbx"):
        bpy.ops.import_scene.fbx(filepath=fp)
    elif low.endswith(".obj"):
        bpy.ops.wm.obj_import(filepath=fp)
    else:
        raise ValueError(f"不支持的模型格式 {fp}")
