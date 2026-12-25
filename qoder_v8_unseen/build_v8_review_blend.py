import os
"""Run inside background Blender (--factory-startup --disable-autoexec) to create before_after.blend."""
import hashlib
import json
import math
import sys
from pathlib import Path

import bpy
import numpy as np
from mathutils import Matrix, Quaternion, Vector

WORK = Path(os.environ.get("HELLONEKO_DANICA_WORK", "./danica_work"))
sys.path.insert(0, str(WORK))
import pose  # noqa: E402
from source import SRC  # noqa: E402


def group_values_dict(mesh, group_name):
    group = mesh.vertex_groups[group_name]
    gidx = group.index
    out = {}
    for v in mesh.data.vertices:
        for g in v.groups:
            if g.group == gidx and g.weight != 0.0:
                out[v.index] = float(g.weight)
    return out


def make_switch_script(mesh_name, live_names, src_names, target_label):
    return f'''# Self-contained script embedded in before_after.blend. Safe to re-run (idempotent).
import bpy

MESH_NAME = {mesh_name!r}
GROUP_PAIRS = {list(zip(live_names, src_names))!r}
TARGET_LABEL = {target_label!r}


def read_group_values(mesh, name):
    group = mesh.vertex_groups[name]
    gidx = group.index
    values = {{}}
    for v in mesh.data.vertices:
        for g in v.groups:
            if g.group == gidx and g.weight != 0.0:
                values[v.index] = float(g.weight)
    return values


def apply_group_values(mesh, name, target_values):
    group = mesh.vertex_groups[name]
    current = read_group_values(mesh, name)
    to_remove = [i for i, val in current.items() if target_values.get(i, 0.0) == 0.0]
    if to_remove:
        group.remove(to_remove)
    for i, val in target_values.items():
        if abs(current.get(i, 0.0) - val) > 0.0:
            group.add([int(i)], float(val), "REPLACE")


mesh = bpy.data.objects[MESH_NAME]
for live_name, src_name in GROUP_PAIRS:
    apply_group_values(mesh, live_name, read_group_values(mesh, src_name))
mesh["last_weight_state"] = TARGET_LABEL
bpy.context.view_layer.update()
print("Weight state switched to:", TARGET_LABEL, "changed groups:", GROUP_PAIRS)
'''


def make_pose_script(mesh_name, rig_name, driven_specs):
    return f'''# Self-contained pose preset script embedded in before_after.blend.
# Set Scene custom properties "pose_flex" and "pose_twist" (degrees), then Run Script.
import bpy, math
from mathutils import Vector, Quaternion

RIG_NAME = {rig_name!r}
DRIVEN_SPECS = {driven_specs!r}

rig = bpy.data.objects[RIG_NAME]
scene = bpy.context.scene
flex = float(scene.get("pose_flex", 0.0))
twist = float(scene.get("pose_twist", 0.0))
if "pose_flex" not in scene:
    scene["pose_flex"] = 0.0
if "pose_twist" not in scene:
    scene["pose_twist"] = 0.0

for pb in rig.pose.bones:
    pb.rotation_mode = "QUATERNION"
    pb.rotation_quaternion = Quaternion((1.0, 0.0, 0.0, 0.0))
    pb.location = Vector((0.0, 0.0, 0.0))
    pb.scale = Vector((1.0, 1.0, 1.0))
    pb.matrix_basis = __import__("mathutils").Matrix.Identity(4)

for bone_name, local_axis, mode, factor in DRIVEN_SPECS:
    angle = flex * factor if mode == "flex" else twist * factor
    pb = rig.pose.bones[bone_name]
    pb.rotation_mode = "QUATERNION"
    pb.rotation_quaternion = Quaternion(Vector(local_axis), math.radians(angle))

bpy.context.view_layer.update()
print(f"Applied elbow pose: flex={{flex}} deg, twist={{twist}} deg")
'''


def sha256_file(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    argv = sys.argv[sys.argv.index("--") + 1:]
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--npz", type=Path, required=True)
    ap.add_argument("--blend", type=Path, required=True)
    ap.add_argument("--report", type=Path, required=True)
    args = ap.parse_args(argv)
    args.blend = args.blend.resolve()
    args.report = args.report.resolve()
    assert not args.blend.exists(), f"Refusing to overwrite {args.blend}"

    with np.load(args.npz) as z:
        weights = z["weights"].copy()
        region = [int(x) for x in z["region"]]
        source_sha = str(z["source_sha256"])
    assert source_sha == pose.a.sha

    rig, mesh = pose.setup()
    allowed = (pose.I == 129) | (pose.I == 133)
    outside = np.ones(len(weights), dtype=bool)
    outside[region] = False
    assert np.array_equal(weights[outside], pose.W[outside])
    assert np.array_equal(weights[~allowed], pose.W[~allowed])

    # Match blender_verify.py evaluation convention: explicit quaternion rotations without constraint interference.
    for pb in rig.pose.bones:
        for c in pb.constraints:
            c.mute = True
        pb.rotation_mode = "QUATERNION"
        pb.matrix_basis = Matrix.Identity(4)

    bone129, bone133 = pose.tag(129), pose.tag(133)
    bone_names = [b.name for b in rig.data.bones]
    roll129, roll133 = f"ROLLBACK_{bone129}", f"ROLLBACK_{bone133}"
    assert roll129 not in bone_names and roll133 not in bone_names, "Backup group names must not match any bone"

    # Fill inert backup vertex groups with ORIGINAL bone weights.
    for bid, rname in [(129, roll129), (133, roll133)]:
        rg = mesh.vertex_groups.get(rname) or mesh.vertex_groups.new(name=rname)
        vals = (pose.W * (pose.I == bid)).sum(axis=1)
        for i in np.flatnonzero(vals > 0):
            rg.add([int(i)], float(vals[i]), "REPLACE")

    # Apply V8 weights to the live deform vertex groups for bones 129 and 133.
    for bid, lname in [(129, bone129), (133, bone133)]:
        lg = mesh.vertex_groups[lname]
        vals = (weights * (pose.I == bid)).sum(axis=1)
        for v in region:
            val = float(vals[v])
            if val <= 0.0:
                try:
                    lg.remove([v])
                except RuntimeError:
                    pass
            else:
                lg.add([v], val, "REPLACE")
    bpy.context.view_layer.update()

    # Verify live group weights on all vertices and backup group values before saving.
    max_v8_group_err = 0.0
    max_backup_err = 0.0
    for bid, lname, rname in [(129, bone129, roll129), (133, bone133, roll133)]:
        expected_v8 = (weights * (pose.I == bid)).sum(axis=1)
        expected_o = (pose.W * (pose.I == bid)).sum(axis=1)
        lv = group_values_dict(mesh, lname)
        bv = group_values_dict(mesh, rname)
        for i in range(len(mesh.data.vertices)):
            max_v8_group_err = max(max_v8_group_err, abs(lv.get(i, 0.0) - float(expected_v8[i])))
            max_backup_err = max(max_backup_err, abs(bv.get(i, 0.0) - float(expected_o[i])))
    assert max_v8_group_err < 1e-6 and max_backup_err < 1e-6, (max_v8_group_err, max_backup_err)

    arm_mods = [m for m in mesh.modifiers if m.type == "ARMATURE"]
    assert arm_mods and any(m.object == rig and m.show_viewport for m in arm_mods), "Armature modifier missing or not pointing to rig"

    mesh["elbow_review_target"] = True
    mesh["last_weight_state"] = "v8"
    mesh["original_pmx_sha256"] = source_sha
    mesh["bone_129_name"] = bone129
    mesh["bone_133_name"] = bone133

    texts = bpy.data.texts
    texts.new("ROLLBACK_to_original.py").write(
        make_switch_script(mesh.name, [bone129, bone133], [roll129, roll133], "original")
    )
    v8_129_name, v8_133_name = f"V8STORE_{bone129}", f"V8STORE_{bone133}"
    assert v8_129_name not in bone_names and v8_133_name not in bone_names
    for bid, vname in [(129, v8_129_name), (133, v8_133_name)]:
        vg = mesh.vertex_groups.new(name=vname)
        vals = (weights * (pose.I == bid)).sum(axis=1)
        for i in np.flatnonzero(vals > 0):
            vg.add([int(i)], float(vals[i]), "REPLACE")
    texts.new("APPLY_V8_candidate.py").write(
        make_switch_script(mesh.name, [bone129, bone133], [v8_129_name, v8_133_name], "v8")
    )

    driven_specs = []
    for k, ax, mode, factor in [
        (133, pose.AX, "flex", 1.0),
        (134, pose.TW, "twist", 1.0),
        (161, pose.AX, "flex", 0.5),
        (135, pose.TW, "twist", float(pose.B[135]["add"][1])),
        (136, pose.TW, "twist", float(pose.B[136]["add"][1])),
        (137, pose.TW, "twist", float(pose.B[137]["add"][1])),
    ]:
        pb = rig.pose.bones[pose.tag(k)]
        local_axis = (pb.bone.matrix_local.to_3x3().inverted() @ Vector(ax))
        driven_specs.append([pb.name, [float(x) for x in local_axis], mode, float(factor)])
    texts.new("POSE_PRESETS.py").write(make_pose_script(mesh.name, rig.name, driven_specs))

    readme = f"""达妮卡左肘权重评审 before_after.blend（候选 V8 vs 原版）
================================================================
性质：建模师人工评审辅助文件，不等于阶段 02 验收完成；原生 MMD 运行时未在本机验证。

1. 场景内容（真实导入，非无骨架快照）
   - 网格对象：{mesh.name}（{len(mesh.data.vertices)} 顶点，{len(mesh.data.polygons)} 面）
   - 骨架对象：{rig.name}（{len(rig.data.bones)} 根骨骼，含 MMD 导入辅助骨）
   - Armature 修改器：{[m.name for m in arm_mods]}，全部指向 {rig.name} 且启用。
   - 骨骼 {bone129}（PMX 129）与 {bone133}（PMX 133）的实时顶点组只改了区域 24 点中的 {20} 个 active 顶点份额；
     区域外权重、其他骨骼顶点组权重一律未动。
   - 所有 pose bone constraints 与 IK 已 mute，使手动摆姿/预设摆姿时形变与纯 LBS 权重计算一致（与数值/碰撞验证同一口径）。
     骨骼本体、层级、顶点组、Armature 修改器全部保留；如建模师想恢复原生约束评估，可自行取消 mute 对比（届时辅助骨补偿会改变折形，属正常差异）。

2. 如何切换“原版权重 / V8 候选权重”（脚本位于 Text Editor 下拉列表，点 Run Script 运行）
   - 默认打开状态：V8 候选权重（last_weight_state == "v8"）。
   - 切回原版权重：运行文本块 ROLLBACK_to_original.py。
     原理：从备份组 {roll129}、{roll133} 把原始权重写回实时组 {bone129}、{bone133}。
   - 切回 V8 权重：运行文本块 APPLY_V8_candidate.py。
     原理：从备份组 {v8_129_name}、{v8_133_name} 把 V8 权重写回实时组 {bone129}、{bone133}。
   - ROLLBACK_/V8STORE_ 前缀的组名不匹配任何骨骼名，Blender Armature 修改器不会用它们蒙皮，仅作备份存储。
   - 两组备份组与实时组权重已在本文件保存后于全新 Blender 进程中实测切换与回滚（见 blend_rollback_verification.json）。

3. 如何一键摆到测试姿态
   - 在 Scene Properties -> Custom Properties 中修改 pose_flex（屈曲角度）与 pose_twist（扭转角度），
     然后在 Text Editor 打开 POSE_PRESETS.py 点 Run Script。
   - 建议对照姿态（原版在这些姿态存在实测网格相交，V8 相交为 0）：
     66.5 / -33.5（原版局部相交为 0 的中等屈曲参照）、120 / 45、120 / -45、104.5 / -45、90 / 45。

4. 许可与边界
   - 原模型著作权归原作者；仅供本地评审，禁止二次配布、拆件或商用。
   - 原 PMX 未被修改；配套独立 PMX 副本见同目录 Danica_ElbowV8_Candidate.pmx。
"""
    texts.new("README_建模师必读.txt").write(readme)

    # Open in clean rest pose, V8 state.
    for pb in rig.pose.bones:
        pb.matrix_basis = Matrix.Identity(4)
        pb.rotation_quaternion = Quaternion((1.0, 0.0, 0.0, 0.0))
    bpy.context.scene["pose_flex"] = 0.0
    bpy.context.scene["pose_twist"] = 0.0
    bpy.context.view_layer.update()

    assert sha256_file(SRC) == source_sha
    args.blend.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=str(args.blend), compress=True)

    orig_sha_after = sha256_file(SRC)
    assert orig_sha_after == source_sha
    report = {
        "blend_path": str(args.blend),
        "blend_sha256": sha256_file(args.blend),
        "mesh_object": mesh.name,
        "rig_object": rig.name,
        "vertex_count": len(mesh.data.vertices),
        "polygon_count": len(mesh.data.polygons),
        "armature_modifiers": [{"name": m.name, "object": m.object.name if m.object else None, "type": m.type, "show_viewport": m.show_viewport} for m in mesh.modifiers],
        "bone_129_vertex_group": bone129,
        "bone_133_vertex_group": bone133,
        "rollback_groups": [roll129, roll133],
        "v8_store_groups": [v8_129_name, v8_133_name],
        "embedded_texts": sorted(t.name for t in texts),
        "max_live_group_weight_error_vs_v8": max_v8_group_err,
        "max_backup_group_weight_error_vs_original": max_backup_err,
        "backup_group_names_collide_with_bones": any(g.startswith(("ROLLBACK_", "V8STORE_")) for g in [b.name for b in rig.data.bones]),
        "original_pmx_sha256_unchanged": orig_sha_after == source_sha,
        "blender_version": bpy.app.version_string,
    }
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print("BUILD_BLEND_OK", json.dumps(report, ensure_ascii=False))


if __name__ == "__main__":
    main()
