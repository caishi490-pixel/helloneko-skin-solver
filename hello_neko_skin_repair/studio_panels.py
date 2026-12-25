"""HelloNeko Studio v4.0 扩展面板：野生 AI 清模穿衣、二次元三渲二精修、SVD 减压环与解剖重拓扑。"""

from __future__ import annotations

import json
from pathlib import Path

import bpy
from bpy.props import (
    BoolProperty,
    FloatProperty,
    IntProperty,
    PointerProperty,
    StringProperty,
)
from bpy_extras.io_utils import ExportHelper

from .anime_npr_polish import (
    audit_npr_engine_readiness,
    bake_anime_face_smooth_normals,
    bake_smooth_outline_vertex_color,
    generate_face_sdf_map_in_blender,
)
from .deformation_retopo import (
    compute_snapshot_strain_field,
    insert_strain_relief_loops_in_blender,
    visualize_strain_field_in_blender,
)
from .mesh_cleanup_fit import (
    autofit_and_bind_garment_to_body,
    cleanup_raw_ai_mesh,
)
from .retopo_audit import (
    audit_anatomical_topology_in_blender,
    create_joint_loop_guides_in_blender,
)
from .scene_adapter import capture_rig_snapshot, find_armature_for_mesh
from .template_retopo import (
    NonRigidWrapConfig,
    extract_head_donor_from_character_in_blender,
    wrap_donor_mesh_in_blender,
)


def _resolve_active_mesh(context):
    props = getattr(context.scene, "hnsr_props", None)
    if props is not None and props.target_mesh is not None and props.target_mesh.type == "MESH":
        return props.target_mesh
    obj = context.active_object
    if obj is not None and obj.type == "MESH":
        return obj
    return None


class HNSR_StudioProperties(bpy.types.PropertyGroup):
    # 支柱 2a：野生 AI 粗模净化与跨素体穿衣参数
    cleanup_target_faces: IntProperty(
        name="Target Max Faces",
        description="Auto-decimate raw AI meshes exceeding this polygon count (0 = skip decimation)",
        default=18000,
        min=0,
        max=250000,
    )
    cleanup_min_island_pct: FloatProperty(
        name="Min Island %",
        description="Remove disconnected floating debris smaller than this % of main mesh",
        default=1.5,
        min=0.0,
        max=25.0,
    )
    fit_rest_clearance_mm: FloatProperty(
        name="Rest Clearance (mm)",
        description="Push garment vertices sitting inside body outward by this safety margin",
        default=2.5,
        min=0.0,
        max=20.0,
    )
    fit_auto_align_bbox: BoolProperty(
        name="Auto Align Scale/Pos",
        description="Automatically roughly scale and center unaligned wild AI garments onto body",
        default=False,
    )

    # 支柱 2b：二次元三渲二面部法线与 SDF 参数
    face_material_filter: StringProperty(
        name="Face Mat Filter",
        description="Optional substring to match face material (blank = auto-detect Face/Head)",
        default="",
    )
    face_normal_blend: FloatProperty(
        name="Normal Smooth Blend",
        description="Blend strength toward ellipsoidal anime face lighting normal",
        default=0.85,
        min=0.0,
        max=1.0,
    )
    sdf_resolution: IntProperty(
        name="SDF Resolution",
        description="Output width/height for 2D Face Shadow SDF PNG",
        default=256,
        min=64,
        max=1024,
    )

    # 支柱 3：SVD 泊松等值线减压环与真·建模师供体 ARAP+NICP 拓扑包裹参数
    relief_loop_count: IntProperty(
        name="Relief Loops",
        description="沿泊松标量场等值线切入的解剖减压环数量",
        default=2,
        min=1,
        max=5,
    )
    relief_strain_threshold: FloatProperty(
        name="Compression Threshold",
        description="高应变核心区主压缩阈值 (1 - sigma_2)",
        default=0.20,
        min=0.05,
        max=0.80,
    )
    donor_mesh: PointerProperty(
        name="Donor Template Mesh",
        description="真实建模师好拓扑供体网格（如 VRoid/PMX/雕刻标准头模，严禁程序化蛋壳）",
        type=bpy.types.Object,
        poll=lambda self, obj: obj.type == "MESH",
    )
    atlas_shrink_iters: IntProperty(
        name="ARAP Inner Iters",
        description="每个非刚性 ICP 退火阶段内的 Local-Global SVD ARAP 迭代次数",
        default=4,
        min=1,
        max=12,
    )

    # 状态栏摘要文本
    last_cleanup_summary: StringProperty(name="Cleanup", default="Ready.")
    last_npr_summary: StringProperty(name="NPR Audit", default="Ready.")
    last_topo_summary: StringProperty(name="Topo Audit", default="Ready.")


class HNSR_OT_CleanupRawAI(bpy.types.Operator):
    """一键净化野生 AI 粗模：焊接重顶点、剔除浮空碎块、统一外法线并按引擎面数预算降面。"""

    bl_idname = "hnsr.cleanup_raw_ai"
    bl_label = "Clean Raw AI Mesh"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        mesh_obj = _resolve_active_mesh(context)
        if mesh_obj is None:
            self.report({"ERROR"}, "Select a mesh object to clean.")
            return {"CANCELLED"}
        sp = context.scene.hnsr_studio
        try:
            rep = cleanup_raw_ai_mesh(
                mesh_obj,
                min_island_face_ratio=float(sp.cleanup_min_island_pct) / 100.0,
                target_max_faces=int(sp.cleanup_target_faces),
            )
        except Exception as exc:
            self.report({"ERROR"}, f"Cleanup failed: {exc}")
            return {"CANCELLED"}

        sp.last_cleanup_summary = (
            f"Faces {rep.faces_before:,}->{rep.faces_after:,} | Culled {rep.removed_floating_islands} debris | "
            f"NonManifold={rep.non_manifold_edges_after} ({rep.elapsed_sec:.2f}s)"
        )
        self.report({"INFO"}, sp.last_cleanup_summary)
        return {"FINISHED"}


class HNSR_OT_AutoFitBindGarment(bpy.types.Operator):
    """跨素体防穿模自动穿衣（静止推离 0 穿模 + 置信度图扩散 <=4 骨权重迁移）。"""

    bl_idname = "hnsr.autofit_bind_garment"
    bl_label = "Auto-Fit & Bind to Body"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        garment_obj = _resolve_active_mesh(context)
        body_obj = context.scene.hnsr_props.collider_mesh
        if garment_obj is None or body_obj is None or garment_obj == body_obj:
            self.report({"ERROR"}, "Set both Target Mesh (Garment) and Collider Body (Rigged Body) first.")
            return {"CANCELLED"}
        sp = context.scene.hnsr_studio
        try:
            rep = autofit_and_bind_garment_to_body(
                garment_obj,
                body_obj,
                rest_clearance_mm=float(sp.fit_rest_clearance_mm),
                auto_align_bbox=bool(sp.fit_auto_align_bbox),
            )
        except Exception as exc:
            self.report({"ERROR"}, f"Auto-Fit & Bind failed: {exc}")
            return {"CANCELLED"}

        sp.last_cleanup_summary = (
            f"Bound {rep.garment_verts:,} verts ({rep.anchor_verts:,} anchors + {rep.diffused_verts:,} diffused) | "
            f"Pushed {rep.pushed_rest_verts} rest clip verts | <= {rep.max_influences_per_vert} bones/vert ({rep.elapsed_sec:.2f}s)"
        )
        self.report({"INFO"}, sp.last_cleanup_summary)
        return {"FINISHED"}


class HNSR_OT_BakeFaceNormals(bpy.types.Operator):
    """烘焙二次元面部椭球平滑自定义拆分法线，获得干净柔和的赛璐珞受光。"""

    bl_idname = "hnsr.bake_face_normals"
    bl_label = "Bake Anime Face Normals"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        mesh_obj = _resolve_active_mesh(context)
        if mesh_obj is None:
            self.report({"ERROR"}, "Select a character or face mesh first.")
            return {"CANCELLED"}
        sp = context.scene.hnsr_studio
        rep = bake_anime_face_smooth_normals(
            mesh_obj,
            material_filter=sp.face_material_filter,
            blend_factor=float(sp.face_normal_blend),
        )
        sp.last_npr_summary = f"Baked custom face normals on {rep.target_verts:,} verts (blend={rep.blend_factor:.2f})."
        self.report({"INFO"}, sp.last_npr_summary)
        return {"FINISHED"}


class HNSR_OT_ExportFaceSDF(bpy.types.Operator, ExportHelper):
    """自动生成并导出 2D 二次元面部阴影 SDF 灰度贴图（PNG）。"""

    bl_idname = "hnsr.export_face_sdf"
    bl_label = "Generate Face SDF Map"
    filename_ext = ".png"
    filter_glob: StringProperty(default="*.png", options={"HIDDEN"})

    def invoke(self, context, event):
        self.filepath = "face_sdf.png"
        return super().invoke(context, event)

    def execute(self, context):
        mesh_obj = _resolve_active_mesh(context)
        if mesh_obj is None:
            self.report({"ERROR"}, "Select a character or face mesh first.")
            return {"CANCELLED"}
        sp = context.scene.hnsr_studio
        rep = generate_face_sdf_map_in_blender(
            mesh_obj,
            output_path=self.filepath,
            material_filter=sp.face_material_filter,
            resolution=int(sp.sdf_resolution),
        )
        sp.last_npr_summary = f"Saved {rep.resolution}x{rep.resolution} Face SDF ({rep.coverage_pct}% UV coverage) -> {Path(rep.output_path).name}"
        self.report({"INFO"}, sp.last_npr_summary)
        return {"FINISHED"}


class HNSR_OT_BakeOutlineVertexColor(bpy.types.Operator):
    """将跨 UV 缝焊接平均后的平滑描边法线与曲率粗细烘焙进顶点色通道。"""

    bl_idname = "hnsr.bake_outline_vcol"
    bl_label = "Bake Outline Vertex Color"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        mesh_obj = _resolve_active_mesh(context)
        if mesh_obj is None:
            self.report({"ERROR"}, "Select a mesh first.")
            return {"CANCELLED"}
        sp = context.scene.hnsr_studio
        rep = bake_smooth_outline_vertex_color(mesh_obj)
        sp.last_npr_summary = f"Baked '{rep.attribute_name}' ({rep.loops_written:,} loops, {rep.coincident_groups:,} welded groups)."
        self.report({"INFO"}, sp.last_npr_summary)
        return {"FINISHED"}


class HNSR_OT_AuditEngineReadiness(bpy.types.Operator):
    """运行 VRoid / PMX / Unity 三渲二实时引擎就绪度全面质检审计。"""

    bl_idname = "hnsr.audit_engine_readiness"
    bl_label = "Run NPR Engine QA Audit"
    bl_options = {"REGISTER"}

    def execute(self, context):
        mesh_obj = _resolve_active_mesh(context)
        if mesh_obj is None:
            self.report({"ERROR"}, "Select a mesh to audit.")
            return {"CANCELLED"}
        sp = context.scene.hnsr_studio
        rep = audit_npr_engine_readiness(mesh_obj)
        mesh_obj["hnsr_engine_qa_json"] = json.dumps(rep.to_dict(), ensure_ascii=False)
        sp.last_npr_summary = (
            f"[{rep.grade}] Tris={rep.triangle_count:,} | Quad={rep.quad_ratio*100:.0f}% | "
            f"NM={rep.non_manifold_edges} | >4Bones={rep.verts_over_4_bones} | "
            f"CustomNorm={rep.has_custom_normals} | OutlineVC={rep.has_outline_color_attr}"
        )
        self.report({"INFO"} if rep.grade == "PASS" else {"WARNING"}, sp.last_npr_summary)
        return {"FINISHED"}


class HNSR_OT_AuditAnatomicalTopology(bpy.types.Operator):
    """审计四边面纯度、6+ 星形极点与各关节边流正交对齐度。"""

    bl_idname = "hnsr.audit_anatomical_topology"
    bl_label = "Audit Joint Edge-Loops"
    bl_options = {"REGISTER"}

    def execute(self, context):
        mesh_obj = _resolve_active_mesh(context)
        if mesh_obj is None:
            self.report({"ERROR"}, "Select a mesh to audit.")
            return {"CANCELLED"}
        sp = context.scene.hnsr_studio
        rep = audit_anatomical_topology_in_blender(mesh_obj)
        mesh_obj["hnsr_topo_audit_json"] = json.dumps(rep.to_dict(), ensure_ascii=False)
        sp.last_topo_summary = (
            f"AnimScore={rep.overall_animation_score:.1f}/100 | Quad={rep.quad_ratio*100:.1f}% | "
            f"Poles={rep.pole_pct:.1f}% (6+ star={rep.valence_6plus_poles}) | Joints={len(rep.joint_scores)}"
        )
        self.report({"INFO"}, sp.last_topo_summary)
        return {"FINISHED"}


class HNSR_OT_CreateLoopGuides(bpy.types.Operator):
    """在角色主要关节处自动生成 3D Curve 解剖环线引导笼。"""

    bl_idname = "hnsr.create_loop_guides"
    bl_label = "Generate Joint Loop Guides"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        mesh_obj = _resolve_active_mesh(context)
        if mesh_obj is None:
            self.report({"ERROR"}, "Select a rigged mesh first.")
            return {"CANCELLED"}
        sp = context.scene.hnsr_studio
        try:
            curve_obj, count = create_joint_loop_guides_in_blender(context, mesh_obj)
        except Exception as exc:
            self.report({"ERROR"}, f"Guide creation failed: {exc}")
            return {"CANCELLED"}
        sp.last_topo_summary = f"Created '{curve_obj.name}' with {count} anatomical joint guide ring(s)."
        self.report({"INFO"}, sp.last_topo_summary)
        return {"FINISHED"}


class HNSR_OT_VisualizeStrainField(bpy.types.Operator):
    """计算多姿态 SVD 主压缩热力图顶点色与 3D 最佳减压折痕流场切线。"""

    bl_idname = "hnsr.visualize_strain_field"
    bl_label = "Compute SVD Crease Field"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        mesh_obj = _resolve_active_mesh(context)
        if mesh_obj is None:
            self.report({"ERROR"}, "Select a rigged mesh first.")
            return {"CANCELLED"}
        sp = context.scene.hnsr_studio
        try:
            arm_obj = find_armature_for_mesh(mesh_obj)
            snap = capture_rig_snapshot(context.scene, mesh_obj, arm_obj=arm_obj, view_layer=context.view_layer)
            field = compute_snapshot_strain_field(snap, strain_threshold=float(sp.relief_strain_threshold))
            attr_name, curve_name = visualize_strain_field_in_blender(context, mesh_obj, snap, field)
        except Exception as exc:
            self.report({"ERROR"}, f"Strain field failed: {exc}")
            return {"CANCELLED"}
        peak_comp = float(field.max_compress_strain.max()) if len(field.max_compress_strain) else 0.0
        sp.last_topo_summary = (
            f"SVD Field: peak_comp={peak_comp:.2f} | hot_faces={len(field.high_strain_faces)} | "
            f"VC='{attr_name}', Curves='{curve_name}'"
        )
        self.report({"INFO"}, sp.last_topo_summary)
        return {"FINISHED"}


class HNSR_OT_InsertReliefLoops(bpy.types.Operator):
    """沿 SVD 主压缩轴垂直方向切入局部解剖减压环（自动精确保留权重与 UV）。"""

    bl_idname = "hnsr.insert_relief_loops"
    bl_label = "Insert SVD Relief Loops"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        mesh_obj = _resolve_active_mesh(context)
        if mesh_obj is None:
            self.report({"ERROR"}, "Select a rigged mesh first.")
            return {"CANCELLED"}
        sp = context.scene.hnsr_studio
        try:
            arm_obj = find_armature_for_mesh(mesh_obj)
            snap = capture_rig_snapshot(context.scene, mesh_obj, arm_obj=arm_obj, view_layer=context.view_layer)
            field = compute_snapshot_strain_field(snap, strain_threshold=float(sp.relief_strain_threshold))
            rep = insert_strain_relief_loops_in_blender(
                mesh_obj,
                snap,
                field,
                n_loops=int(sp.relief_loop_count),
                strain_threshold=float(sp.relief_strain_threshold),
            )
        except Exception as exc:
            self.report({"ERROR"}, f"Relief loop surgery failed: {exc}")
            return {"CANCELLED"}
        sp.last_topo_summary = (
            f"Inserted {rep.loops_inserted} relief loop(s): verts {rep.verts_before}->{rep.verts_after} | "
            f"FlowAlign {rep.alignment_before:.1f}->{rep.alignment_after:.1f}/100 ({rep.elapsed_sec:.2f}s)"
        )
        self.report({"INFO"}, sp.last_topo_summary)
        return {"FINISHED"}


class HNSR_OT_ExtractHeadDonor(bpy.types.Operator):
    """从当前选中的真实建模师角色（VRM/PMX/VRoid）中提取真实头部网格与原生表情作为供体。"""

    bl_idname = "hnsr.extract_head_donor"
    bl_label = "Extract Real Head Donor"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        char_obj = _resolve_active_mesh(context)
        if char_obj is None:
            self.report({"ERROR"}, "请先选中一个真实的绑骨角色网格。")
            return {"CANCELLED"}
        sp = context.scene.hnsr_studio
        try:
            donor = extract_head_donor_from_character_in_blender(
                context, char_obj, material_filter=sp.face_material_filter
            )
            sp.donor_mesh = donor
        except Exception as exc:
            self.report({"ERROR"}, f"提取头部供体失败: {exc}")
            return {"CANCELLED"}
        n_keys = max(0, len(donor.data.shape_keys.key_blocks) - 1) if donor.data.shape_keys else 0
        sp.last_topo_summary = (
            f"已提取真实供体 '{donor.name}': {len(donor.data.vertices):,} verts, "
            f"{len(donor.data.polygons):,} polys, {n_keys} 个原生表情键"
        )
        self.report({"INFO"}, sp.last_topo_summary)
        return {"FINISHED"}


class HNSR_OT_TransferAnimeFaceAtlas(bpy.types.Operator):
    """使用真·余切 Local-Global ARAP + 非刚性 ICP 将真实建模师供体网格包裹迁移至目标高模。"""

    bl_idname = "hnsr.transfer_face_atlas"
    bl_label = "ARAP + NICP Wrap Donor -> Target"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        target_obj = _resolve_active_mesh(context)
        sp = context.scene.hnsr_studio
        donor_obj = sp.donor_mesh
        if target_obj is None:
            self.report({"ERROR"}, "请先指定目标高模（Target Mesh）。")
            return {"CANCELLED"}
        if donor_obj is None or donor_obj == target_obj:
            self.report({"ERROR"}, "请先指定真实的建模师供体网格（Donor Template Mesh），或点击 Extract Real Head Donor 从现成角色提取。")
            return {"CANCELLED"}
        try:
            cfg = NonRigidWrapConfig(arap_inner_iters=int(sp.atlas_shrink_iters))
            new_obj, rep, _ = wrap_donor_mesh_in_blender(
                context, donor_obj=donor_obj, target_obj=target_obj, config=cfg
            )
            new_obj["hnsr_wrap_report_json"] = json.dumps(rep.__dict__, ensure_ascii=False)
        except Exception as exc:
            self.report({"ERROR"}, f"ARAP+NICP 包裹迁移失败: {exc}")
            return {"CANCELLED"}
        sp.last_topo_summary = (
            f"已包裹 '{rep.output_name}': {rep.donor_polys:,} polys (Quad={rep.donor_quad_ratio*100:.0f}%) | "
            f"Err={rep.mean_fit_error_mm:.2f}mm ({rep.mean_fit_error_pct:.2f}%) | "
            f"ARAP={rep.total_arap_iters}it, PCG={rep.total_pcg_iters}it | Keys={len(rep.transferred_shapekeys)} ({rep.elapsed_sec:.2f}s)"
        )
        self.report({"INFO"}, sp.last_topo_summary)
        return {"FINISHED"}


class HNSR_PT_AICleanupFitPanel(bpy.types.Panel):
    bl_label = "Wild AI Cleanup & Auto-Fit"
    bl_idname = "HNSR_PT_ai_cleanup_fit"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "HelloNeko"
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        layout = self.layout
        sp = context.scene.hnsr_studio
        box1 = layout.box()
        box1.label(text="Raw AI Coarse Mesh Cleanup", icon="BRUSH_DATA")
        box1.prop(sp, "cleanup_target_faces")
        box1.prop(sp, "cleanup_min_island_pct")
        box1.operator("hnsr.cleanup_raw_ai", icon="MOD_DECIM")

        box2 = layout.box()
        box2.label(text="Cross-Body Anti-Clip Auto-Fit", icon="MOD_CLOTH")
        box2.prop(sp, "fit_rest_clearance_mm")
        box2.prop(sp, "fit_auto_align_bbox")
        box2.operator("hnsr.autofit_bind_garment", icon="GROUP_VERTEX")
        layout.label(text=sp.last_cleanup_summary)


class HNSR_PT_AnimeNPRPanel(bpy.types.Panel):
    bl_label = "Anime NPR Polish & Engine QA"
    bl_idname = "HNSR_PT_anime_npr"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "HelloNeko"
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        layout = self.layout
        sp = context.scene.hnsr_studio
        box = layout.box()
        box.label(text="Face Normals, SDF & Outline VC", icon="SHADING_RENDERED")
        box.prop(sp, "face_material_filter")
        box.prop(sp, "face_normal_blend")
        box.operator("hnsr.bake_face_normals", icon="NORMALS_VERTEX")
        box.prop(sp, "sdf_resolution")
        box.operator("hnsr.export_face_sdf", icon="IMAGE_DATA")
        box.operator("hnsr.bake_outline_vcol", icon="VPAINT_HLT")

        box_qa = layout.box()
        box_qa.label(text="VRoid / PMX / Unity Engine QA", icon="CHECKMARK")
        box_qa.operator("hnsr.audit_engine_readiness", icon="VIEWZOOM")
        layout.label(text=sp.last_npr_summary)


class HNSR_PT_AnatomicalTopoPanel(bpy.types.Panel):
    bl_label = "Anatomical Retopo & SVD Loops"
    bl_idname = "HNSR_PT_anatomical_topo"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "HelloNeko"
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        layout = self.layout
        sp = context.scene.hnsr_studio

        box_audit = layout.box()
        box_audit.label(text="Topology Audit & Joint Guides", icon="MESH_GRID")
        box_audit.operator("hnsr.audit_anatomical_topology", icon="VIEWZOOM")
        box_audit.operator("hnsr.create_loop_guides", icon="CURVE_NCIRCLE")

        box_svd = layout.box()
        box_svd.label(text="Route 3: SVD Strain Relief Loops", icon="MOD_DISPLACE")
        row = box_svd.row(align=True)
        row.prop(sp, "relief_loop_count")
        row.prop(sp, "relief_strain_threshold")
        box_svd.operator("hnsr.visualize_strain_field", icon="VPAINT_HLT")
        box_svd.operator("hnsr.insert_relief_loops", icon="SCULPTMODE_HLT")

        box_atlas = layout.box()
        box_atlas.label(text="Route 1: Real Donor ARAP + NICP Wrap", icon="USER")
        box_atlas.prop(sp, "donor_mesh")
        box_atlas.operator("hnsr.extract_head_donor", icon="EYEDROPPER")
        box_atlas.prop(sp, "atlas_shrink_iters")
        box_atlas.operator("hnsr.transfer_face_atlas", icon="OUTLINER_OB_MESH")

        layout.label(text=sp.last_topo_summary)


STUDIO_CLASSES = (
    HNSR_StudioProperties,
    HNSR_OT_CleanupRawAI,
    HNSR_OT_AutoFitBindGarment,
    HNSR_OT_BakeFaceNormals,
    HNSR_OT_ExportFaceSDF,
    HNSR_OT_BakeOutlineVertexColor,
    HNSR_OT_AuditEngineReadiness,
    HNSR_OT_AuditAnatomicalTopology,
    HNSR_OT_CreateLoopGuides,
    HNSR_OT_VisualizeStrainField,
    HNSR_OT_InsertReliefLoops,
    HNSR_OT_ExtractHeadDonor,
    HNSR_OT_TransferAnimeFaceAtlas,
    HNSR_PT_AICleanupFitPanel,
    HNSR_PT_AnimeNPRPanel,
    HNSR_PT_AnatomicalTopoPanel,
)


def register() -> None:
    for cls in STUDIO_CLASSES:
        bpy.utils.register_class(cls)
    bpy.types.Scene.hnsr_studio = PointerProperty(type=HNSR_StudioProperties)


def unregister() -> None:
    if hasattr(bpy.types.Scene, "hnsr_studio"):
        del bpy.types.Scene.hnsr_studio
    for cls in reversed(STUDIO_CLASSES):
        bpy.utils.unregister_class(cls)
