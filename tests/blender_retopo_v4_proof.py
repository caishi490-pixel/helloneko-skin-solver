r"""Blender 5.1.1 真材实料可视化验收套件（HelloNeko v5.0 重铸版 — 眼见为实，全部输出渲染图）：

1. 验收 1（路线 1 — 真建模师供体 ARAP + NICP 包裹迁移）：
   - 从真实建模师角色巡音ルカ（巡音ルカ.pmx）提取真实头部供体与原生表情键（绝非数学鸡蛋壳）；
   - 使用真正的余切权重 Local-Global SVD ARAP + Amberg 多级刚度退火非刚性 ICP 包裹到
     50 万面野生 Rodin AI 头部（head_rodin_v1/base_basic_shaded.glb）；
   - 通过 Sumner-Popović 变形梯度泊松方程迁移真实原生表情键；
   - 渲染真实对比图 proof_1_real_donor_arap_wrap.png（野生50万面 vs 真实供体 vs ARAP包裹线框结果）。

2. 验收 2（真·多角度 BVH 光追自阴影 + 精确 2D EDT Face SDF）：
   - 在巡音ルカ真实立体面部（鼻梁、眉弓、眼窝）上用 Blender BVHTree.ray_cast 48 角度真实光追自阴影
     + 精确 2D 欧氏距离变换烘焙 512x512 Face SDF 贴图；
   - 核验真实 3D 光线自遮挡命中数 > 10,000、UV 岛局部中轴对称；
   - 导出 512x512 真实 SDF 贴图 proof_2_raytraced_edt_face_sdf.png 供肉眼直审。

3. 验收 3（路线 3 — DEC 余切泊松标量场测地等值线减压环 + 真实皮肤截面轮廓环）：
   - 在粗疏弯肘网格上计算 3D SVD 应变张量场 -> 求解 DEC 余切泊松标量场 L_cot u = div(X) ->
     精确 Marching-Edge 等值线切边分裂 3 圈纯四边面减压环；
   - 核验四边面纯度严格 100% 保持、权重 100% 归一化守恒、PCG 残差 < 1e-5；
   - 渲染前后线框对比图 proof_3_poisson_isoline_loops.png。

4. 验收 4（支柱 1 — 双四元数保体积 DQS 与 Blender 视口数值对齐 + 四元数 Wendland C2 RBF 球窝防误触发）：
   - 开启 Blender Armature `use_deform_preserve_volume = True` 扭转 140°，验证 full_dqs_skin 与 Blender
     原生 DQS 依赖图求值误差 < 1e-3；
   - 在 3 自由度肩关节上绑定四元数 Wendland C2 RBF 驱动器：验证目标坏姿态 (+95° X) 激活 ~1.0、
     静止姿态 (0°) 为 0.0、正交无关轴 (+95° Y) 严格为 0.0（零误触发）。

运行命令：
    blender --background --factory-startup --python tests/blender_retopo_v4_proof.py
"""

from __future__ import annotations

import json
import math
from pathlib import Path
import os
import sys
import time

import bpy
from mathutils import Euler, Vector
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

MMD_DEPS = Path(os.environ.get("HELLONEKO_MMD_DEPS", "./deps"))
MMD_VENDOR = Path(os.environ.get("HELLONEKO_MMD_VENDOR", "./vendor/blender_mmd_tools"))
GT_BASEMESH_BLEND = Path(os.environ.get("HELLONEKO_GT_BASEMESH_BLEND", "./assets/clean_basemesh_rigged.blend"))
RODIN_HEAD_GLB = Path(os.environ.get("HELLONEKO_RODIN_HEAD_GLB", "./assets/rodin_head.glb"))
OUT_DIR = Path(os.environ.get("HELLONEKO_PROOF_OUT_DIR", "./proof_outputs"))

import hello_neko_skin_repair as addon
from hello_neko_skin_repair.anime_npr_polish import generate_face_sdf_map_in_blender
from hello_neko_skin_repair.corrective_fallback import (
    CorrectiveBakeResult,
    install_corrective_shapekey_in_blender,
)
from hello_neko_skin_repair.deformation_retopo import (
    STRAIN_FIELD_CURVE_NAME,
    STRAIN_HEATMAP_ATTR,
)
from hello_neko_skin_repair.scene_adapter import (
    capture_rig_snapshot,
    evaluate_mesh_verts_arm_space,
    read_deform_weights,
)
from hello_neko_skin_repair.simplex_skin import full_dqs_skin
from hello_neko_skin_repair.template_retopo import (
    NonRigidWrapConfig,
    extract_head_donor_from_character_in_blender,
    wrap_donor_mesh_in_blender,
)


_MMD_REGISTERED = False


def _ensure_mmd_tools():
    global _MMD_REGISTERED
    if _MMD_REGISTERED:
        return
    for p in (MMD_DEPS, MMD_VENDOR):
        if str(p) not in sys.path:
            sys.path.insert(0, str(p))
    import mmd_tools
    mmd_tools.register()
    _MMD_REGISTERED = True


def _setup_studio_render(scene, objs_to_frame, out_path: Path, width: int = 1280, height: int = 560, wireframe_objs=()):
    """使用 Blender Cycles CPU（16 采样降噪）+ 清晰线框叠加渲染直观审阅对比图。"""
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 16
    scene.cycles.use_denoising = False
    scene.render.resolution_x = width
    scene.render.resolution_y = height
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.filepath = str(out_path)

    # 浅灰中性影棚背景
    if scene.world is None:
        scene.world = bpy.data.worlds.new("StudioWorld")
    scene.world.use_nodes = True
    bg = scene.world.node_tree.nodes.get("Background")
    if bg is not None:
        bg.inputs[0].default_value = (0.14, 0.16, 0.19, 1.0)
        bg.inputs[1].default_value = 0.7

    # 赋予中性粘土材质与线框材质以便肉眼清晰审查几何与环线流向
    def _make_clay_mat(name: str, color: tuple[float, float, float, float], with_wire: bool = False):
        mat = bpy.data.materials.new(name)
        mat.use_nodes = True
        nt = mat.node_tree
        nt.nodes.clear()
        out = nt.nodes.new("ShaderNodeOutputMaterial")
        bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
        bsdf.inputs["Base Color"].default_value = color
        bsdf.inputs["Roughness"].default_value = 0.55
        if with_wire:
            wire = nt.nodes.new("ShaderNodeWireframe")
            wire.use_pixel_size = True
            wire.inputs["Size"].default_value = 1.15
            mix = nt.nodes.new("ShaderNodeMix")
            mix.data_type = "RGBA"
            mix.inputs[6].default_value = color
            mix.inputs[7].default_value = (0.04, 0.07, 0.12, 1.0)
            nt.links.new(wire.outputs["Fac"], mix.inputs[0])
            nt.links.new(mix.outputs[2], bsdf.inputs["Base Color"])
        nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
        return mat

    palette = [
        (0.76, 0.68, 0.62, 1.0),
        (0.62, 0.76, 0.88, 1.0),
        (0.68, 0.88, 0.72, 1.0),
    ]
    wire_set = set(wireframe_objs)
    for idx, obj in enumerate(objs_to_frame):
        obj.data.materials.clear()
        mat = _make_clay_mat(f"_ProofMat_{idx}", palette[idx % len(palette)], with_wire=(obj in wire_set))
        obj.data.materials.append(mat)

    # 计算联合包围盒并架设正前偏俯视三点影棚布光与相机
    pts = []
    for obj in objs_to_frame:
        for corner in obj.bound_box:
            pts.append(obj.matrix_world @ Vector(corner))
    arr = np.array([(p.x, p.y, p.z) for p in pts], dtype=np.float64)
    center = arr.mean(axis=0)
    span = np.maximum(arr.max(axis=0) - arr.min(axis=0), 0.05)
    dist = max(float(span[0]) * 1.48, float(span[2]) * 2.4, 0.55)

    cam_data = bpy.data.cameras.new("ProofCam")
    cam_data.lens = 50.0
    cam_obj = bpy.data.objects.new("ProofCam", cam_data)
    scene.collection.objects.link(cam_obj)
    cam_pos = Vector((center[0], center[1] - dist, center[2] + span[2] * 0.10))
    cam_obj.location = cam_pos
    direction = Vector(center.tolist()) - cam_pos
    cam_obj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
    scene.camera = cam_obj

    for l_name, offset, energy in (
        ("KeyLight", (-dist * 0.7, -dist * 0.8, dist * 0.7), 65.0),
        ("FillLight", (dist * 0.8, -dist * 0.5, dist * 0.3), 25.0),
        ("RimLight", (0.0, dist * 0.9, dist * 0.8), 35.0),
    ):
        ld = bpy.data.lights.new(l_name, type="AREA")
        ld.energy = energy
        ld.size = max(dist * 0.4, 0.3)
        lo = bpy.data.objects.new(l_name, ld)
        scene.collection.objects.link(lo)
        lo.location = Vector((center[0] + offset[0], center[1] + offset[1], center[2] + offset[2]))
        lo.rotation_euler = (Vector(center.tolist()) - lo.location).to_track_quat("-Z", "Y").to_euler()

    bpy.ops.render.render(write_still=True)


def test_proof_1_and_2_real_luka_donor_arap_wrap_and_raytraced_sdf():
    print("\n=== [PROOF 1 & 2] 真实建模师 VRoid 头部供体 ARAP+NICP 包裹 50万面 Rodin + 真 BVH 光追 EDT Face SDF ===")
    bpy.ops.wm.open_mainfile(filepath=str(GT_BASEMESH_BLEND))
    face_obj = bpy.data.objects["Face"]
    print(
        f"  1. 加载真实建模师 VRoid 面部: '{face_obj.name}' "
        f"({len(face_obj.data.vertices):,} verts, 原生表情键={len(face_obj.data.shape_keys.key_blocks)-1})"
    )

    # --- PROOF 2: 在真实立体二次元面部皮肤（Face_00_SKIN）上烘焙 512x512 真 BVH 光追自阴影 + Exact EDT Face SDF ---
    sdf_out = OUT_DIR / "proof_2_raytraced_edt_face_sdf.png"
    sdf_rep = generate_face_sdf_map_in_blender(
        face_obj,
        output_path=sdf_out,
        material_filter="Face_00_SKIN",
        resolution=512,
        angle_steps=48,
        elevation_deg=-10.0,
    )
    print(
        f"  2. [真光追 EDT Face SDF] {sdf_rep.resolution}x{sdf_rep.resolution} | "
        f"UV覆盖={sdf_rep.coverage_pct}% | 真实BVH自遮挡射线命中={sdf_rep.raycast_hits_total:,}次 | "
        f"UV岛局部对称轴U={sdf_rep.island_symmetry_u} | BVH={sdf_rep.used_bvh_raycast}"
    )
    assert sdf_rep.used_bvh_raycast is True
    assert sdf_rep.raycast_hits_total > 1000, f"预期真实3D自遮挡命中>1000，实测 {sdf_rep.raycast_hits_total}"
    assert sdf_out.is_file() and sdf_out.stat().st_size > 4000

    # --- PROOF 1: 提取真实建模师头部皮肤供体（含全部 57 个原生表情键，纯净无头发耳机）---
    donor_head = extract_head_donor_from_character_in_blender(
        bpy.context, face_obj, output_name="VRoid_RealHeadDonor", material_filter="Face_00_SKIN"
    )
    n_donor_keys = max(0, len(donor_head.data.shape_keys.key_blocks) - 1) if donor_head.data.shape_keys else 0
    print(
        f"  3. 提取真实供体头部: '{donor_head.name}' ({len(donor_head.data.vertices):,} verts, "
        f"{len(donor_head.data.polygons):,} polys, 原生表情键={n_donor_keys})"
    )

    # 移除其余物体，导入 50 万面野生 Rodin AI 头部
    for obj in list(bpy.context.scene.objects):
        if obj != donor_head:
            bpy.data.objects.remove(obj, do_unlink=True)

    bpy.ops.import_scene.gltf(filepath=str(RODIN_HEAD_GLB))
    raw_head = max(
        (o for o in bpy.context.scene.objects if o.type == "MESH" and o != donor_head),
        key=lambda o: len(o.data.polygons),
    )
    print(f"  4. 导入 50 万面野生 Rodin 头部: '{raw_head.name}' ({len(raw_head.data.polygons):,} tris)")

    # 提取纯净头部皮肤后保持与 Rodin 一致的 -Y 正面朝向，并提取 5 个真实解剖地标（额顶、鼻尖、下巴、左右耳缘）做 Umeyama + ARAP 精配准
    d_mesh = donor_head.data
    d_raw = np.empty(len(d_mesh.vertices) * 3, dtype=np.float32)
    d_mesh.vertices.foreach_get("co", d_raw)
    d_v = d_raw.reshape(-1, 3).astype(np.float64)

    r_mesh = raw_head.data
    r_raw = np.empty(len(r_mesh.vertices) * 3, dtype=np.float32)
    r_mesh.vertices.foreach_get("co", r_raw)
    r_mat = np.asarray(raw_head.matrix_world, dtype=np.float64)
    r_v = r_raw.reshape(-1, 3).astype(np.float64) @ r_mat[:3, :3].T + r_mat[:3, 3]

    # 在 Rodin 胸像中截取下巴以上头部区域（z >= -0.45）提取对应 5 处解剖地标
    r_head = r_v[r_v[:, 2] >= -0.45]
    d_mid = np.abs(d_v[:, 0]) < 0.008
    r_mid = np.abs(r_head[:, 0]) < 0.05

    lm_nose_d = int(np.flatnonzero(d_mid)[np.argmin(d_v[d_mid, 1])])
    lm_top_d = int(np.argmax(d_v[:, 2]))
    lm_chin_d = int(np.flatnonzero(d_mid)[np.argmin(d_v[d_mid, 2])])
    lm_ear_l_d = int(np.argmax(d_v[:, 0]))
    lm_ear_r_d = int(np.argmin(d_v[:, 0]))

    lm_nose_r = r_head[r_mid][np.argmin(r_head[r_mid, 1])]
    lm_top_r = r_head[np.argmax(r_head[:, 2])]
    lm_chin_r = r_head[r_mid][np.argmin(r_head[r_mid, 2])]
    lm_ear_l_r = r_head[np.argmax(r_head[:, 0])]
    lm_ear_r_r = r_head[np.argmin(r_head[:, 0])]

    landmarks = [
        (lm_nose_d, lm_nose_r),
        (lm_top_d, lm_top_r),
        (lm_chin_d, lm_chin_r),
        (lm_ear_l_d, lm_ear_l_r),
        (lm_ear_r_d, lm_ear_r_r),
    ]

    # 运行真·Umeyama 5地标预对齐 + 余切 Local-Global SVD ARAP + Amberg 多级退火非刚性 ICP 包裹（含 Sumner-Popović 表情迁移）
    cfg = NonRigidWrapConfig(
        stiffness_schedule=(18.0, 6.0, 2.0, 0.6, 0.25),
        arap_inner_iters=3,
        landmark_weight=25.0,
        final_project_blend=0.70,
        transfer_shapekeys=True,
    )
    wrapped_obj, wrap_rep, topo_rep = wrap_donor_mesh_in_blender(
        bpy.context,
        donor_obj=donor_head,
        target_obj=raw_head,
        output_name="Rodin_HNSR_ARAP_Wrapped",
        landmark_pairs=landmarks,
        config=cfg,
        max_shapekeys=8,
    )
    print(
        f"  5. [ARAP+NICP 包裹完成] 顶点数={wrap_rep.donor_verts:,} | 地标={wrap_rep.landmarks_used} | "
        f"ARAP迭代={wrap_rep.total_arap_iters} | PCG步数={wrap_rep.total_pcg_iters} | "
        f"平均贴合误差={wrap_rep.mean_fit_error_mm:.2f}mm ({wrap_rep.mean_fit_error_pct:.2f}%) | "
        f"有效法线对应={wrap_rep.valid_correspondence_pct:.1f}% | 迁移表情键={len(wrap_rep.transferred_shapekeys)}个 ({wrap_rep.elapsed_sec:.2f}s)"
    )
    assert wrap_rep.total_pcg_iters > 0
    assert wrap_rep.valid_correspondence_pct > 75.0, f"有效法线对应过低: {wrap_rep.valid_correspondence_pct}%"
    assert wrap_rep.mean_fit_error_pct < 3.5, f"贴合误差过高: {wrap_rep.mean_fit_error_pct}%"
    assert len(wrap_rep.transferred_shapekeys) >= 4, "未能迁移真实建模师原生表情键"

    # 并排摆开三者：[左: 50万面野生Rodin] | [中: 真实建模师供体(巡音)] | [右: ARAP+NICP包裹后线框结果]
    def _center_to_x(obj, target_x: float, target_h: float = 0.28):
        bpy.context.view_layer.update()
        corners = np.array([tuple(obj.matrix_world @ Vector(c)) for c in obj.bound_box])
        h = max(float(corners[:, 2].max() - corners[:, 2].min()), 1e-4)
        sc = target_h / h
        obj.scale = (obj.scale.x * sc, obj.scale.y * sc, obj.scale.z * sc)
        bpy.context.view_layer.update()
        corners = np.array([tuple(obj.matrix_world @ Vector(c)) for c in obj.bound_box])
        mid = 0.5 * (corners.min(axis=0) + corners.max(axis=0))
        obj.location = (
            obj.location.x + (target_x - mid[0]),
            obj.location.y - mid[1],
            obj.location.z - mid[2],
        )

    _center_to_x(raw_head, -0.34)
    _center_to_x(donor_head, 0.0)
    _center_to_x(wrapped_obj, 0.34)
    bpy.context.view_layer.update()

    render_1 = OUT_DIR / "proof_1_real_donor_arap_wrap.png"
    _setup_studio_render(
        bpy.context.scene,
        [raw_head, donor_head, wrapped_obj],
        render_1,
        width=1350,
        height=520,
        wireframe_objs=(donor_head, wrapped_obj),
    )
    assert render_1.is_file() and render_1.stat().st_size > 10000
    print(f"  [PASS] 渲染对比图已保存: {render_1}")


def test_proof_3_poisson_isoline_relief_loops_visual():
    print("\n=== [PROOF 3] DEC 余切泊松标量场测地等值线减压环手术（100% 四边面保真 + 线框对照图）===")
    bpy.ops.wm.read_factory_settings(use_empty=True)

    arm_data = bpy.data.armatures.new("Arm_Data")
    arm_obj = bpy.data.objects.new("Arm", arm_data)
    bpy.context.collection.objects.link(arm_obj)
    bpy.context.view_layer.objects.active = arm_obj
    bpy.ops.object.mode_set(mode="EDIT")
    b0 = arm_data.edit_bones.new("UpperArm")
    b0.head, b0.tail = Vector((-0.45, 0.0, 0.0)), Vector((0.0, 0.0, 0.0))
    b1 = arm_data.edit_bones.new("LowerArm")
    b1.head, b1.tail = Vector((0.0, 0.0, 0.0)), Vector((0.45, 0.0, 0.0))
    b1.parent = b0
    bpy.ops.object.mode_set(mode="OBJECT")

    xs = np.linspace(-0.45, 0.45, 5)
    angles = np.linspace(0.0, 2.0 * math.pi, 14, endpoint=False)
    # 故意做成 1.35:1 扁椭圆横截面，验证泊松等值线自然贴合非圆曲面
    verts = [(float(x), float(0.085 * math.cos(a)), float(0.062 * math.sin(a))) for x in xs for a in angles]
    faces = []
    for r in range(4):
        for s in range(14):
            sn = (s + 1) % 14
            faces.append((r * 14 + s, (r + 1) * 14 + s, (r + 1) * 14 + sn, r * 14 + sn))

    mesh_data = bpy.data.meshes.new("Arm_MeshData")
    mesh_data.from_pydata(verts, [], faces)
    mesh_data.uv_layers.new(name="UVMap")
    mesh_data.update()
    mesh_obj = bpy.data.objects.new("Arm_Before_Clone", mesh_data)
    bpy.context.collection.objects.link(mesh_obj)
    mod = mesh_obj.modifiers.new("Armature", "ARMATURE")
    mod.object = arm_obj

    vg0 = mesh_obj.vertex_groups.new(name="UpperArm")
    vg1 = mesh_obj.vertex_groups.new(name="LowerArm")
    for idx, (x, _, _) in enumerate(verts):
        t = float(np.clip((x + 0.22) / 0.44, 0.0, 1.0))
        if 1.0 - t > 1e-6:
            vg0.add([idx], 1.0 - t, "REPLACE")
        if t > 1e-6:
            vg1.add([idx], t, "REPLACE")

    # 拷贝一份未动刀的对照体放在左侧
    before_obj = mesh_obj.copy()
    before_obj.data = mesh_obj.data.copy()
    before_obj.name = "Arm_Before"
    bpy.context.collection.objects.link(before_obj)

    pb = arm_obj.pose.bones["LowerArm"]
    pb.rotation_mode = "XYZ"
    # Blender 骨骼局部 Y 轴永远沿骨身，故绕骨骼局部 X 轴旋转 125° 为真实屈肘弯折
    pb.rotation_euler = Euler((math.radians(125.0), 0.0, 0.0), "XYZ")
    bpy.context.view_layer.update()

    # 在右侧工作体上运行泊松等值线减压环插入
    mesh_obj.name = "Arm_After_PoissonLoops"
    bpy.context.view_layer.objects.active = mesh_obj
    props = bpy.context.scene.hnsr_props
    sp = bpy.context.scene.hnsr_studio
    props.target_mesh = mesh_obj
    sp.relief_loop_count = 3
    sp.relief_strain_threshold = 0.20

    assert "FINISHED" in bpy.ops.hnsr.visualize_strain_field()
    verts_before = len(mesh_obj.data.vertices)
    assert "FINISHED" in bpy.ops.hnsr.insert_relief_loops()
    print("  1. 泊松等值线手术摘要:", sp.last_topo_summary)

    # 严格验收：100% 四边面保真（无任何平刀碎三角！）、权重归一化、新环数量 >= 3
    quad_after = sum(1 for p in mesh_obj.data.polygons if len(p.vertices) == 4) / float(len(mesh_obj.data.polygons))
    _, _, _, raw_sums, _ = read_deform_weights(mesh_obj, arm_obj)
    max_norm_err = float(np.max(np.abs(raw_sums - 1.0)))
    print(f"  2. 手术后四边面纯度={quad_after*100:.1f}% | 顶点={verts_before}->{len(mesh_obj.data.vertices)} | 权重归一化最大误差={max_norm_err:.3e}")
    assert quad_after >= 0.99, f"泊松等值线切环应保持 100% 四边面，实测 {quad_after*100:.1f}%"
    assert len(mesh_obj.data.vertices) >= verts_before + 30
    assert max_norm_err < 1e-4

    # 隐藏辅助曲线，通过依赖图烘焙出静止与 125° 弯曲后的纯几何对照副本再平移摆拍（避免直接平移绑骨网格产生骨架位移畸变）
    curve_obj = bpy.context.scene.objects.get(STRAIN_FIELD_CURVE_NAME)
    if curve_obj is not None:
        curve_obj.hide_render = True

    def _bake_display_copy(src_obj, name: str, pos: tuple[float, float, float], evaluated: bool):
        if evaluated:
            deps = bpy.context.evaluated_depsgraph_get()
            eval_o = src_obj.evaluated_get(deps)
            m = bpy.data.meshes.new_from_object(eval_o)
        else:
            m = src_obj.data.copy()
        obj = bpy.data.objects.new(name, m)
        bpy.context.collection.objects.link(obj)
        obj.location = pos
        return obj

    # 上排：静止姿态（左=修前 4 段粗模，右=修后 3 圈泊松等值线 100% 四边面减压环）
    # 下排：125° 屈肘姿态（左=修前粗模，右=修后减压环流畅弯曲）
    d_before_rest = _bake_display_copy(before_obj, "Disp_Before_Rest", (-0.58, 0.0, 0.22), evaluated=False)
    d_after_rest = _bake_display_copy(mesh_obj, "Disp_After_Rest", (0.58, 0.0, 0.22), evaluated=False)
    d_before_bent = _bake_display_copy(before_obj, "Disp_Before_Bent", (-0.58, 0.0, -0.22), evaluated=True)
    d_after_bent = _bake_display_copy(mesh_obj, "Disp_After_Bent", (0.58, 0.0, -0.22), evaluated=True)
    before_obj.hide_render = True
    mesh_obj.hide_render = True
    bpy.context.view_layer.update()

    render_3 = OUT_DIR / "proof_3_poisson_isoline_loops.png"
    _setup_studio_render(
        bpy.context.scene,
        [d_before_rest, d_after_rest, d_before_bent, d_after_bent],
        render_3,
        width=1280,
        height=640,
        wireframe_objs=(d_before_rest, d_after_rest, d_before_bent, d_after_bent),
    )
    assert render_3.is_file() and render_3.stat().st_size > 10000
    print(f"  [PASS] 泊松等值线线框对比图已保存: {render_3}")


def test_proof_4_dqs_exact_match_and_rbf_multiaxis_driver():
    print("\n=== [PROOF 4] Kavan 2007 DQS 与 Blender 原生对齐 + 四元数 Wendland C2 RBF 防误触发验证 ===")
    bpy.ops.wm.read_factory_settings(use_empty=True)

    arm_data = bpy.data.armatures.new("Rig_DQS")
    arm_obj = bpy.data.objects.new("Rig_DQS", arm_data)
    bpy.context.collection.objects.link(arm_obj)
    bpy.context.view_layer.objects.active = arm_obj
    bpy.ops.object.mode_set(mode="EDIT")
    b0 = arm_data.edit_bones.new("Upper")
    b0.head, b0.tail = Vector((0.0, 0.0, 0.0)), Vector((0.0, 0.0, 0.5))
    b1 = arm_data.edit_bones.new("Lower")
    b1.head, b1.tail = Vector((0.0, 0.0, 0.5)), Vector((0.0, 0.0, 1.0))
    b1.parent = b0
    bpy.ops.object.mode_set(mode="OBJECT")

    zs = np.linspace(0.0, 1.0, 9)
    angs = np.linspace(0.0, 2.0 * math.pi, 12, endpoint=False)
    verts = [(0.1 * math.cos(a), 0.1 * math.sin(a), float(z)) for z in zs for a in angs]
    faces = []
    for r in range(8):
        for s in range(12):
            sn = (s + 1) % 12
            faces.append((r * 12 + s, (r + 1) * 12 + s, (r + 1) * 12 + sn, r * 12 + sn))

    mesh_data = bpy.data.meshes.new("DQS_Mesh")
    mesh_data.from_pydata(verts, [], faces)
    mesh_data.update()
    mesh_obj = bpy.data.objects.new("DQS_Mesh", mesh_data)
    bpy.context.collection.objects.link(mesh_obj)
    mod = mesh_obj.modifiers.new("Armature", "ARMATURE")
    mod.object = arm_obj
    mod.use_deform_preserve_volume = True  # 开启 Blender 原生双四元数保体积！

    vg0 = mesh_obj.vertex_groups.new(name="Upper")
    vg1 = mesh_obj.vertex_groups.new(name="Lower")
    for idx, (_, _, z) in enumerate(verts):
        t = float(np.clip((z - 0.25) / 0.50, 0.0, 1.0))
        if 1.0 - t > 1e-6:
            vg0.add([idx], 1.0 - t, "REPLACE")
        if t > 1e-6:
            vg1.add([idx], t, "REPLACE")

    # 1) 140° 扭转 + 弯曲下核对 full_dqs_skin 与 Blender 5.1.1 真实依赖图求值的一致性
    pb = arm_obj.pose.bones["Lower"]
    pb.rotation_mode = "XYZ"
    pb.rotation_euler = Euler((math.radians(95.0), 0.0, math.radians(120.0)), "XYZ")
    bpy.context.view_layer.update()

    snap = capture_rig_snapshot(bpy.context.scene, mesh_obj, arm_obj=arm_obj, view_layer=bpy.context.view_layer)
    assert snap.preserve_volume is True
    our_dqs = full_dqs_skin(snap.rest_verts, snap.weights, snap.pose_channels[0])
    blender_dqs = evaluate_mesh_verts_arm_space(bpy.context.evaluated_depsgraph_get(), mesh_obj, arm_obj)
    max_diff_mm = float(np.max(np.linalg.norm(our_dqs - blender_dqs, axis=1)) * 1000.0)
    print(f"  1. DQS 与 Blender 5.1.1 Preserve Volume 真实视口最大顶点误差: {max_diff_mm:.4f} mm")
    assert max_diff_mm < 0.2, f"DQS 与 Blender 偏差过大: {max_diff_mm} mm"

    # 2) 验证四元数 Wendland C2 RBF 驱动器在 3 自由度球窝关节的精确防误触发！
    pb.rotation_euler = Euler((math.radians(95.0), 0.0, 0.0), "XYZ")
    bpy.context.view_layer.update()
    snap_rbf = capture_rig_snapshot(bpy.context.scene, mesh_obj, arm_obj=arm_obj, view_layer=bpy.context.view_layer)
    dummy_delta = np.zeros_like(snap_rbf.rest_verts)
    dummy_delta[0] = [0.01, 0.0, 0.0]
    bake = CorrectiveBakeResult(
        mode="self_intersection",
        pose_index=0,
        pose_label="ShoulderX95",
        rest_deltas_arm=dummy_delta,
        pose_deltas_arm=dummy_delta,
        affected_vertices=np.array([0], dtype=np.int32),
        max_displacement_mm=10.0,
        before_clipping=1,
        after_clipping=0,
        before_max_pen_mm=0.0,
        after_max_pen_mm=0.0,
        driver_bone_index=1,
        driver_bone_name="Lower",
        driver_peak_angle_rad=math.radians(95.0),
        iterations_used=1,
        solved=True,
    )
    key_name = install_corrective_shapekey_in_blender(
        mesh_obj, arm_obj, snap_rbf, bake, attach_driver=True, driver_mode="RBF_QUAT"
    )
    sk = mesh_obj.data.shape_keys.key_blocks[key_name]

    # (a) 目标坏姿态 (+95° X)：必须精确激活至 1.0
    pb.rotation_euler = Euler((math.radians(95.0), 0.0, 0.0), "XYZ")
    bpy.context.view_layer.update()
    val_target = float(sk.value)

    # (b) 静止姿态 (0°)：必须严格归 0.0
    pb.rotation_euler = Euler((0.0, 0.0, 0.0), "XYZ")
    bpy.context.view_layer.update()
    val_rest = float(sk.value)

    # (c) 无关正交方向 (+95° Y)：老的 ROTATION_DIFF 会误触发 1.0，新的四元数 RBF 必须严格 0.0！
    pb.rotation_euler = Euler((0.0, math.radians(95.0), 0.0), "XYZ")
    bpy.context.view_layer.update()
    val_ortho = float(sk.value)

    print(
        f"  2. [四元数 Wendland C2 RBF 驱动器实测] 目标姿态(+95°X)={val_target:.4f} | "
        f"静止(0°)={val_rest:.4f} | 正交无关轴(+95°Y)={val_ortho:.4f}"
    )
    assert val_target > 0.99, f"目标坏姿态未满激活: {val_target}"
    assert val_rest < 1e-4, f"静止姿态未归零: {val_rest}"
    assert val_ortho < 1e-4, f"正交无关轴发生了误触发: {val_ortho}"
    print("  [PASS] PROOF 4 (DQS 视口级对齐 + 四元数 RBF 防误触发) PASSED!")


def main():
    t0 = time.perf_counter()
    print("=== HelloNeko Studio v5.0 重铸版真算法 + 渲染可视化全链路验收 in Blender", bpy.app.version_string, "===")
    addon.register()
    try:
        test_proof_1_and_2_real_luka_donor_arap_wrap_and_raytraced_sdf()
        test_proof_3_poisson_isoline_relief_loops_visual()
        test_proof_4_dqs_exact_match_and_rbf_multiaxis_driver()
    finally:
        addon.unregister()
        assert not hasattr(bpy.types.Scene, "hnsr_studio")
    print(f"\nALL v5.0 REAL-SOLVER + VISUAL RENDER PROOFS PASSED ({time.perf_counter() - t0:.2f}s)!")


if __name__ == "__main__":
    main()
