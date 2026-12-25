"""Blender 3D 视口主界面：HelloNeko 通用抗穿模与局部零退步蒙皮修复套件。"""

from __future__ import annotations

from dataclasses import dataclass
import json
from typing import Any

import bpy
from bpy.props import (
    BoolProperty,
    EnumProperty,
    FloatProperty,
    IntProperty,
    PointerProperty,
    StringProperty,
)
from bpy_extras.io_utils import ExportHelper
import numpy as np

from .adaptive_solver import (
    RepairResult,
    SolverConfig,
    solve_local_skin_repair,
    solve_multi_island_batch,
)
from .auto_diagnose import (
    DiagnosisReport,
    build_editable_region,
    diagnose_snapshot_poses,
    split_seed_clusters,
)
from .corrective_fallback import (
    CorrectiveBakeResult,
    install_corrective_shapekey_in_blender,
    solve_inter_object_corrective_shapekey,
    solve_self_intersection_corrective_shapekey,
)
from .diff_io import (
    apply_diff_to_mesh,
    build_weights_diff,
    rollback_diff_on_mesh,
    save_weights_diff,
)
from .inter_object_clip import (
    InterObjectCollisionContext,
    InterObjectDiagnosisReport,
    diagnose_inter_object_poses,
)
from .scene_adapter import (
    RigAssetSnapshot,
    capture_collider_snapshot,
    capture_rig_snapshot,
    create_preview_duplicate,
    find_armature_for_mesh,
    write_weights_to_mesh,
)
from .symmetry_mirror import mirror_weights_lr


EDITABLE_PREVIEW_VG = "HNSR_Editable_Preview"
DEFAULT_LOCK_VG = "HNSR_Lock"
ROLLBACK_PROP_KEY = "hnsr_last_diff_json"


@dataclass
class _SessionState:
    snapshot: RigAssetSnapshot | None = None
    collider_snapshot: RigAssetSnapshot | None = None
    diagnosis: DiagnosisReport | None = None
    inter_diagnosis: InterObjectDiagnosisReport | None = None
    active_seeds: np.ndarray | None = None
    seed_clusters: list[np.ndarray] | None = None
    region: np.ndarray | None = None
    focus_faces: np.ndarray | None = None
    result: RepairResult | None = None
    batch_weights: np.ndarray | None = None
    diff_payload: dict[str, Any] | None = None
    last_corrective: CorrectiveBakeResult | None = None
    preview_mesh_name: str = ""


_SESSION = _SessionState()


def clear_session_state() -> None:
    _SESSION.snapshot = None
    _SESSION.collider_snapshot = None
    _SESSION.diagnosis = None
    _SESSION.inter_diagnosis = None
    _SESSION.active_seeds = None
    _SESSION.seed_clusters = None
    _SESSION.region = None
    _SESSION.focus_faces = None
    _SESSION.result = None
    _SESSION.batch_weights = None
    _SESSION.diff_payload = None
    _SESSION.last_corrective = None
    _SESSION.preview_mesh_name = ""


def parse_frame_spec(spec: str, current_frame: int) -> list[int] | None:
    """解析帧范围字符串（如 '1, 12, 24' 或 '1-25:4'）；留空则返回 None 表示仅采样当前视口姿态。"""
    text = (spec or "").strip()
    if not text:
        return None
    frames: list[int] = []
    for token in text.split(","):
        part = token.strip()
        if not part:
            continue
        if "-" in part:
            step = 1
            if ":" in part:
                range_part, step_part = part.split(":", 1)
                step = max(1, int(step_part.strip()))
            else:
                range_part = part
            lo_s, hi_s = range_part.split("-", 1)
            lo, hi = int(lo_s.strip()), int(hi_s.strip())
            if hi < lo:
                lo, hi = hi, lo
            frames.extend(range(lo, hi + 1, step))
        else:
            frames.append(int(part))
    if not frames:
        return [int(current_frame)]
    seen: set[int] = set()
    ordered: list[int] = []
    for f in frames:
        if f not in seen:
            seen.add(f)
            ordered.append(f)
    return ordered


def _resolve_target_mesh(context):
    props = context.scene.hnsr_props
    if props.target_mesh is not None and props.target_mesh.type == "MESH":
        return props.target_mesh
    obj = context.active_object
    if obj is not None and obj.type == "MESH":
        return obj
    return None


def _write_region_preview_vg(mesh_obj, region_verts: np.ndarray, seed_verts: np.ndarray) -> None:
    vg = mesh_obj.vertex_groups.get(EDITABLE_PREVIEW_VG)
    if vg is not None:
        mesh_obj.vertex_groups.remove(vg)
    vg = mesh_obj.vertex_groups.new(name=EDITABLE_PREVIEW_VG)
    if len(region_verts):
        vg.add(region_verts.tolist(), 0.5, "REPLACE")
    if len(seed_verts):
        vg.add(seed_verts.tolist(), 1.0, "REPLACE")


class HNSR_Properties(bpy.types.PropertyGroup):
    target_mesh: PointerProperty(
        name="Target Mesh",
        description="Skinned character or garment mesh to diagnose and repair (defaults to active mesh)",
        type=bpy.types.Object,
        poll=lambda self, obj: obj.type == "MESH",
    )
    collider_mesh: PointerProperty(
        name="Collider Body (Opt)",
        description="Optional inner body/collider mesh for dual-mesh garment-vs-body anti-clipping",
        type=bpy.types.Object,
        poll=lambda self, obj: obj.type == "MESH",
    )
    repair_mode: EnumProperty(
        name="Anti-Clip Mode",
        items=[
            ("AUTO", "Auto (Self + Collider)", "Check self-intersection, plus garment-vs-collider if Collider Body is set"),
            ("SELF_ONLY", "Self-Intersection Only", "Only check single-mesh joint self-intersections"),
            ("INTER_ONLY", "Garment vs Body Only", "Only check outer garment penetration against Collider Body"),
        ],
        default="AUTO",
    )
    pose_mode: EnumProperty(
        name="Pose Source",
        items=[
            ("CURRENT", "Current Pose", "Inspect and repair the current viewport pose"),
            ("FRAMES", "Frame List / Range", "Sample multiple timeline frames (e.g. '1, 15, 30' or '1-40:5')"),
        ],
        default="CURRENT",
    )
    frame_spec: StringProperty(
        name="Frames",
        description="Comma-separated frames or start-end:step ranges (e.g. '1, 15, 30' or '1-30:5')",
        default="",
    )
    lock_group_name: StringProperty(
        name="Lock Vertex Group",
        description="Vertices with weight >= 0.5 in this group will never be modified",
        default=DEFAULT_LOCK_VG,
    )
    cluster_mode: EnumProperty(
        name="Island Scope",
        items=[
            ("PRIMARY", "Largest Island Only", "Focus on the largest connected collision island"),
            ("BATCH", "Batch All Islands", "Solve every disconnected collision island sequentially"),
            ("ALL", "Merge All Islands", "Solve all detected collision seeds together in one region"),
        ],
        default="PRIMARY",
    )
    expand_rings: IntProperty(
        name="Expand Rings (N)",
        description="Topological N-ring neighborhood around detected colliding seed vertices",
        default=1,
        min=0,
        max=6,
    )
    max_active_bones: IntProperty(
        name="Max Active Bones (K)",
        description="Number of interacting bones allowed in local K-bone simplex redistribution",
        default=4,
        min=2,
        max=8,
    )
    custom_bone_names: StringProperty(
        name="Override Active Bones",
        description="Optional comma-separated bone names (leave empty for automatic top-K + borrowed bone detection)",
        default="",
    )
    time_budget_sec: FloatProperty(
        name="CPU Time Budget (s)",
        description="Maximum wall-clock CPU seconds before returning best anytime solution",
        default=12.0,
        min=0.5,
        max=300.0,
    )
    random_iterations: IntProperty(
        name="Exploration Steps",
        description="Random simplex exploration iterations before multiscale coordinate refinement",
        default=400,
        min=0,
        max=10000,
    )
    corrective_clearance_mm: FloatProperty(
        name="ShapeKey Clearance (mm)",
        description="Target safety gap (mm) when baking inverse-LBS corrective shape key fallback",
        default=3.0,
        min=0.5,
        max=25.0,
    )
    corrective_falloff_mm: FloatProperty(
        name="ShapeKey Falloff (mm)",
        description="Geodesic feathering radius (mm) for corrective shape key pushout",
        default=55.0,
        min=10.0,
        max=250.0,
    )
    attach_corrective_driver: BoolProperty(
        name="Auto Bone Driver",
        description="Automatically bind a smooth bone-rotation Driver to the baked corrective shape key",
        default=True,
    )
    allow_partial_apply: BoolProperty(
        name="Allow Partial Apply",
        description="Allow applying PARTIAL_REDUCED weight edits (never overrides INFEASIBLE rejections)",
        default=False,
    )
    last_status: StringProperty(name="Status", default="IDLE")
    last_summary: StringProperty(name="Summary", default="Select a skinned mesh and click Scan Clipping.")
    last_recommendation: StringProperty(name="Recommendation", default="")


class HNSR_OT_MarkLockedVertices(bpy.types.Operator):
    """将编辑模式下当前选中的顶点加入锁定顶点组（HNSR_Lock），求解时永不修改。"""

    bl_idname = "hnsr.mark_locked_vertices"
    bl_label = "Lock Selected Vertices"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        mesh_obj = _resolve_target_mesh(context)
        if mesh_obj is None:
            self.report({"ERROR"}, "No target mesh selected.")
            return {"CANCELLED"}
        props = context.scene.hnsr_props
        lock_name = (props.lock_group_name or DEFAULT_LOCK_VG).strip()
        props.lock_group_name = lock_name

        was_edit = context.mode == "EDIT_MESH"
        if was_edit:
            bpy.ops.object.mode_set(mode="OBJECT")

        selected_ids = [v.index for v in mesh_obj.data.vertices if v.select]
        vg = mesh_obj.vertex_groups.get(lock_name) or mesh_obj.vertex_groups.new(name=lock_name)
        if selected_ids:
            vg.add(selected_ids, 1.0, "REPLACE")
            self.report({"INFO"}, f"Locked {len(selected_ids)} vertex/vertices in '{lock_name}'.")
        else:
            self.report({"WARNING"}, f"Created/verified '{lock_name}', but no vertices were selected.")

        if was_edit:
            bpy.ops.object.mode_set(mode="EDIT")
        return {"FINISHED"}


class HNSR_OT_ScanCollisions(bpy.types.Operator):
    """扫描采样姿态的单网格自交与/或跨物体（衣服 vs 身体）穿透，自动构建可编辑区。"""

    bl_idname = "hnsr.scan_collisions"
    bl_label = "Scan Clipping"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        mesh_obj = _resolve_target_mesh(context)
        if mesh_obj is None:
            self.report({"ERROR"}, "Select a skinned mesh object first.")
            return {"CANCELLED"}
        props = context.scene.hnsr_props
        col_obj = props.collider_mesh
        if col_obj == mesh_obj:
            col_obj = None

        use_inter = (col_obj is not None) and props.repair_mode in ("AUTO", "INTER_ONLY")
        use_self = (props.repair_mode in ("AUTO", "SELF_ONLY")) or (not use_inter)
        if props.repair_mode == "INTER_ONLY" and col_obj is None:
            self.report({"ERROR"}, "Garment vs Body mode requires selecting a Collider Body mesh.")
            return {"CANCELLED"}

        try:
            arm_obj = find_armature_for_mesh(mesh_obj)
            frames = (
                parse_frame_spec(props.frame_spec, context.scene.frame_current)
                if props.pose_mode == "FRAMES"
                else None
            )
            snapshot = capture_rig_snapshot(
                context.scene,
                mesh_obj,
                arm_obj=arm_obj,
                frames=frames,
                lock_group_name=(props.lock_group_name or "").strip() or None,
                view_layer=context.view_layer,
            )
            col_snapshot = (
                capture_collider_snapshot(
                    context.scene, col_obj, snapshot, view_layer=context.view_layer
                )
                if use_inter and col_obj is not None
                else None
            )
            self_rep = diagnose_snapshot_poses(snapshot, prefer_bvh=True) if use_self else None
            inter_rep = (
                diagnose_inter_object_poses(snapshot, col_snapshot, prefer_bvh=True)
                if use_inter and col_snapshot is not None
                else None
            )
        except Exception as exc:
            self.report({"ERROR"}, f"Scan failed: {exc}")
            return {"CANCELLED"}

        _SESSION.snapshot = snapshot
        _SESSION.collider_snapshot = col_snapshot
        _SESSION.diagnosis = self_rep
        _SESSION.inter_diagnosis = inter_rep
        _SESSION.result = None
        _SESSION.batch_weights = None
        _SESSION.diff_payload = None
        _SESSION.last_corrective = None

        self_cnt = self_rep.total_collisions if self_rep is not None else 0
        inter_cnt = inter_rep.total_clipping_contacts if inter_rep is not None else 0
        worst_pen = inter_rep.worst_penetration_mm if inter_rep is not None else 0.0

        seed_parts = []
        if self_rep is not None and len(self_rep.all_seed_vertices):
            seed_parts.append(self_rep.all_seed_vertices)
        if inter_rep is not None and len(inter_rep.all_seed_garment_verts):
            seed_parts.append(inter_rep.all_seed_garment_verts)

        if (self_cnt + inter_cnt) == 0 or not seed_parts:
            _SESSION.active_seeds = np.empty(0, dtype=np.int32)
            _SESSION.seed_clusters = []
            _SESSION.region = np.empty(0, dtype=np.int32)
            _SESSION.focus_faces = np.empty(0, dtype=np.int32)
            props.last_status = "ALREADY_CLEAN"
            props.last_summary = (
                f"Scanned {snapshot.pose_channels.shape[0]} pose(s): 0 self-intersections, 0 body poke-throughs."
            )
            props.last_recommendation = "No weight or corrective edits required."
            self.report({"INFO"}, props.last_summary)
            return {"FINISHED"}

        combined_seeds = np.unique(np.concatenate(seed_parts)).astype(np.int32)
        clusters = split_seed_clusters(snapshot.triangles, len(snapshot.rest_verts), combined_seeds)
        _SESSION.seed_clusters = clusters

        active_seeds = (
            clusters[0] if props.cluster_mode == "PRIMARY" and clusters else combined_seeds
        )
        _SESSION.active_seeds = active_seeds

        region, focus_faces = build_editable_region(
            snapshot.triangles,
            len(snapshot.rest_verts),
            active_seeds,
            expand_rings=props.expand_rings,
            focus_extra_rings=2,
            locked_mask=snapshot.locked_mask,
        )
        _SESSION.region = region
        _SESSION.focus_faces = focus_faces
        _write_region_preview_vg(mesh_obj, region, active_seeds)

        props.last_status = "SCANNED_BAD_POSES"
        dqs_note = " [DQS active]" if snapshot.preserve_volume else ""
        props.last_summary = (
            f"Self={self_cnt} | BodyClip={inter_cnt} (max {worst_pen:.1f}mm) | "
            f"{len(clusters)} island(s) | {len(active_seeds)} seeds -> {len(region)} verts{dqs_note}"
        )
        props.last_recommendation = (
            f"Editable zone saved to '{EDITABLE_PREVIEW_VG}'. Click Run Multiscale Weight Repair next."
        )
        self.report({"INFO"}, props.last_summary)
        return {"FINISHED"}


class HNSR_OT_RunRepair(bpy.types.Operator):
    """运行自适应多尺度 K 骨单纯形局部权重修复（支持单孤岛与多孤岛批量模式）。"""

    bl_idname = "hnsr.run_repair"
    bl_label = "Run Weight Repair"
    bl_options = {"REGISTER"}

    def execute(self, context):
        mesh_obj = _resolve_target_mesh(context)
        if mesh_obj is None:
            self.report({"ERROR"}, "Select a skinned mesh object first.")
            return {"CANCELLED"}
        props = context.scene.hnsr_props

        if _SESSION.snapshot is None or _SESSION.snapshot.mesh_name != mesh_obj.name:
            scan_ret = bpy.ops.hnsr.scan_collisions()
            if "FINISHED" not in scan_ret:
                return {"CANCELLED"}

        snapshot = _SESSION.snapshot
        col_snapshot = _SESSION.collider_snapshot
        self_rep = _SESSION.diagnosis
        inter_rep = _SESSION.inter_diagnosis
        region = _SESSION.region
        focus_faces = _SESSION.focus_faces
        assert snapshot is not None

        total_init = (self_rep.total_collisions if self_rep else 0) + (
            inter_rep.total_clipping_contacts if inter_rep else 0
        )
        if total_init == 0:
            self.report({"INFO"}, "Selected poses are already clipping-free.")
            return {"FINISHED"}
        if region is None or len(region) == 0:
            self.report({"ERROR"}, "Editable region is empty (check your Lock Vertex Group).")
            return {"CANCELLED"}

        active_bones = None
        custom_text = (props.custom_bone_names or "").strip()
        if custom_text:
            name_to_col = {n: i for i, n in enumerate(snapshot.bone_names)}
            parsed_bones = []
            for raw_name in custom_text.split(","):
                bname = raw_name.strip()
                if not bname:
                    continue
                if bname not in name_to_col:
                    self.report({"ERROR"}, f"Override bone '{bname}' not found among deform bones.")
                    return {"CANCELLED"}
                parsed_bones.append(name_to_col[bname])
            if len(parsed_bones) < 2:
                self.report({"ERROR"}, "Override Active Bones requires at least 2 bone names.")
                return {"CANCELLED"}
            active_bones = parsed_bones

        use_self = self_rep is not None
        use_inter = inter_rep is not None and col_snapshot is not None
        cfg = SolverConfig(
            random_iterations=int(props.random_iterations),
            time_budget_sec=float(props.time_budget_sec),
            max_active_bones=int(props.max_active_bones),
            enable_self_collision=use_self,
            enable_inter_collision=use_inter,
        )
        rest_ignore = self_rep.rest_ignore_pairs if self_rep is not None else None
        monitored = inter_rep.monitored_collider_verts if inter_rep is not None else None
        borrowed = inter_rep.penetrating_bones_ranked if inter_rep is not None else None

        try:
            if props.cluster_mode == "BATCH" and _SESSION.seed_clusters and len(_SESSION.seed_clusters) > 1:
                merged_w, batch_res = solve_multi_island_batch(
                    snapshot,
                    _SESSION.seed_clusters,
                    expand_rings=props.expand_rings,
                    config=cfg,
                    excluded_collision_pairs=rest_ignore,
                    collider_snapshot=col_snapshot,
                    monitored_collider_verts=monitored,
                    borrowed_bones=borrowed,
                )
                result = batch_res[0]
                result.candidate_weights = merged_w
                result.region = np.unique(np.concatenate([r.region for r in batch_res])).astype(np.int32)
                result.active_bones = tuple(sorted({b for r in batch_res for b in r.active_bones}))
                result.active_bone_names = tuple(snapshot.bone_names[b] for b in result.active_bones)
                result.changed_vertex_count = int(
                    np.count_nonzero(np.any(np.abs(merged_w - snapshot.weights) > 1e-8, axis=1))
                )
                _SESSION.batch_weights = merged_w
            else:
                inter_ctx = (
                    InterObjectCollisionContext(
                        snapshot.triangles, focus_faces, col_snapshot, monitored
                    )
                    if use_inter and col_snapshot is not None and monitored is not None
                    else None
                )
                result = solve_local_skin_repair(
                    snapshot,
                    region=region,
                    focus_faces=focus_faces,
                    active_bones=active_bones,
                    seed_vertices=_SESSION.active_seeds,
                    config=cfg,
                    excluded_collision_pairs=rest_ignore,
                    inter_object_ctx=inter_ctx,
                    borrowed_bones=borrowed,
                    collider_snapshot=col_snapshot,
                    monitored_collider_verts=monitored,
                )
            diff_payload = build_weights_diff(snapshot, result)
        except Exception as exc:
            self.report({"ERROR"}, f"Solver failed: {exc}")
            return {"CANCELLED"}

        _SESSION.result = result
        _SESSION.diff_payload = diff_payload

        props.last_status = result.status
        holdout_str = f" | Holdout={result.holdout_collisions}" if snapshot.pose_channels.shape[0] >= 2 else ""
        pen_str = (
            f" | Pen {result.baseline.max_penetration_mm:.1f}->{result.best.max_penetration_mm:.1f}mm"
            if use_inter
            else ""
        )
        props.last_summary = (
            f"[{result.status}] Clip {result.baseline.total_collisions}->{result.best.total_collisions}"
            f"{pen_str}{holdout_str} | Reg={result.best.structural_cases} | "
            f"Verts={result.changed_vertex_count} | {result.elapsed_sec:.2f}s"
        )
        props.last_recommendation = result.recommendation

        if result.status == "INFEASIBLE_NEED_HELPER_OR_SHAPEKEY":
            self.report(
                {"WARNING"},
                f"{result.triage_message} Click 'Bake Corrective Shape Key' to resolve via inverse-LBS shape key.",
            )
        else:
            self.report({"INFO"}, props.last_summary)
        return {"FINISHED"}


class HNSR_OT_BakeCorrectiveShapeKey(bpy.types.Operator):
    """自动烘焙逆 LBS 矫正形态键与骨骼旋转角平滑驱动器，彻底消除纯权重无解的残余穿模。"""

    bl_idname = "hnsr.bake_corrective_shapekey"
    bl_label = "Bake Corrective Shape Key"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        mesh_obj = _resolve_target_mesh(context)
        if mesh_obj is None:
            self.report({"ERROR"}, "Select a target mesh first.")
            return {"CANCELLED"}
        props = context.scene.hnsr_props

        if _SESSION.snapshot is None or _SESSION.snapshot.mesh_name != mesh_obj.name:
            scan_ret = bpy.ops.hnsr.scan_collisions()
            if "FINISHED" not in scan_ret:
                return {"CANCELLED"}

        snapshot = _SESSION.snapshot
        col_snapshot = _SESSION.collider_snapshot
        inter_rep = _SESSION.inter_diagnosis
        self_rep = _SESSION.diagnosis
        assert snapshot is not None

        arm_obj = find_armature_for_mesh(mesh_obj)
        try:
            if col_snapshot is not None and inter_rep is not None and inter_rep.total_clipping_contacts > 0:
                worst_pose = max(inter_rep.per_pose, key=lambda r: (r.clipping_count, r.max_penetration_mm)).pose_index
                bake = solve_inter_object_corrective_shapekey(
                    snapshot,
                    col_snapshot,
                    inter_rep.monitored_collider_verts,
                    pose_idx=worst_pose,
                    clearance_mm=float(props.corrective_clearance_mm),
                    falloff_radius_m=float(props.corrective_falloff_mm) / 1000.0,
                    prefer_bvh=True,
                )
            else:
                worst_pose = (
                    max(self_rep.per_pose, key=lambda r: r.collision_count).pose_index
                    if self_rep is not None and self_rep.per_pose
                    else 0
                )
                bake = solve_self_intersection_corrective_shapekey(
                    snapshot,
                    pose_idx=worst_pose,
                    focus_faces=_SESSION.focus_faces,
                    ignore_pairs=self_rep.rest_ignore_pairs if self_rep else None,
                    push_step_mm=float(props.corrective_clearance_mm),
                    falloff_radius_m=float(props.corrective_falloff_mm) / 1000.0,
                    prefer_bvh=True,
                )

            key_name = install_corrective_shapekey_in_blender(
                mesh_obj,
                arm_obj,
                snapshot,
                bake,
                attach_driver=bool(props.attach_corrective_driver),
            )
            context.view_layer.update()
        except Exception as exc:
            self.report({"ERROR"}, f"Corrective shape key bake failed: {exc}")
            return {"CANCELLED"}

        _SESSION.last_corrective = bake
        props.last_status = "CORRECTIVE_SOLVED" if bake.solved else "CORRECTIVE_PARTIAL"
        props.last_summary = (
            f"[{props.last_status}] ShapeKey '{key_name}': Clip {bake.before_clipping}->{bake.after_clipping} "
            f"| MaxDisp={bake.max_displacement_mm:.1f}mm | Driver={bake.driver_bone_name}"
        )
        props.last_recommendation = (
            "Rest pose remains 100% unmodified; Driver activates smoothly toward bad pose."
        )
        self.report({"INFO"}, props.last_summary)
        return {"FINISHED"}


class HNSR_OT_MirrorWeightsLR(bpy.types.Operator):
    """将单侧修复后的局部权重按 L <-> R 对称骨骼与对称顶点无损镜像到对侧。"""

    bl_idname = "hnsr.mirror_weights_lr"
    bl_label = "Mirror Repair L <-> R"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        mesh_obj = _resolve_target_mesh(context)
        if mesh_obj is None or _SESSION.snapshot is None or _SESSION.result is None:
            self.report({"ERROR"}, "Run Weight Repair first before mirroring L <-> R.")
            return {"CANCELLED"}

        snapshot = _SESSION.snapshot
        result = _SESSION.result
        mirrored_w, m_rep = mirror_weights_lr(
            snapshot.rest_verts,
            snapshot.bone_names,
            snapshot.weights,
            result.candidate_weights,
            edited_vertices=result.region,
            locked_mask=snapshot.locked_mask,
        )
        if m_rep.mirrored_vertices == 0:
            self.report({"WARNING"}, "No symmetric counterpart vertices/bones matched within tolerance.")
            return {"CANCELLED"}

        result.candidate_weights = mirrored_w
        result.region = np.unique(
            np.concatenate([result.region, np.asarray(m_rep.mirrored_vertex_indices, dtype=np.int32)])
        ).astype(np.int32)
        all_mirror_bones = set(result.active_bones)
        name_to_idx = {n: i for i, n in enumerate(snapshot.bone_names)}
        for a, b in m_rep.bone_pairs_used:
            if a in name_to_idx:
                all_mirror_bones.add(name_to_idx[a])
            if b in name_to_idx:
                all_mirror_bones.add(name_to_idx[b])
        result.active_bones = tuple(sorted(all_mirror_bones))
        result.active_bone_names = tuple(snapshot.bone_names[i] for i in result.active_bones)
        _SESSION.diff_payload = build_weights_diff(snapshot, result)

        props = context.scene.hnsr_props
        props.last_summary = (
            f"Mirrored {m_rep.mirrored_vertices}/{m_rep.source_vertices} vert(s) across "
            f"{len(m_rep.bone_pairs_used)} L/R bone pair(s) (max match err {m_rep.max_match_distance_mm:.2f}mm)."
        )
        self.report({"INFO"}, props.last_summary)
        return {"FINISHED"}


class HNSR_OT_PreviewSideBySide(bpy.types.Operator):
    """在原网格旁创建无损副本并写入候选权重，用于修前修后并排对比预览。"""

    bl_idname = "hnsr.preview_side_by_side"
    bl_label = "Preview Side-by-Side"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        mesh_obj = _resolve_target_mesh(context)
        if mesh_obj is None or _SESSION.snapshot is None or _SESSION.result is None:
            self.report({"ERROR"}, "Run Weight Repair before creating a preview.")
            return {"CANCELLED"}

        result = _SESSION.result
        snapshot = _SESSION.snapshot
        dup = create_preview_duplicate(context, mesh_obj)
        write_weights_to_mesh(
            dup,
            snapshot.bone_names,
            result.candidate_weights,
            vertex_indices=result.region,
        )
        _SESSION.preview_mesh_name = dup.name
        context.view_layer.update()
        self.report({"INFO"}, f"Created lossless preview copy '{dup.name}' (original mesh untouched).")
        return {"FINISHED"}


class HNSR_OT_ApplyRepair(bpy.types.Operator):
    """将验收通过的稀疏权重差量应用到目标网格（支持原生 Ctrl+Z 撤销与一键回滚）。"""

    bl_idname = "hnsr.apply_repair"
    bl_label = "Apply Weights (Undoable)"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        mesh_obj = _resolve_target_mesh(context)
        props = context.scene.hnsr_props
        if mesh_obj is None or _SESSION.result is None or _SESSION.diff_payload is None:
            self.report({"ERROR"}, "Run Weight Repair before applying.")
            return {"CANCELLED"}

        result = _SESSION.result
        diff_payload = _SESSION.diff_payload

        if result.status == "INFEASIBLE_NEED_HELPER_OR_SHAPEKEY":
            self.report(
                {"ERROR"},
                f"Refused to apply infeasible solution. {result.triage_message} {result.recommendation}",
            )
            return {"CANCELLED"}

        if not diff_payload["safe_to_apply"]:
            if not (result.status == "PARTIAL_REDUCED" and props.allow_partial_apply):
                self.report(
                    {"ERROR"},
                    f"Candidate is not marked safe_to_apply (status={result.status}). "
                    "Inspect preview or use 'Bake Corrective Shape Key' instead.",
                )
                return {"CANCELLED"}

        arm_obj = find_armature_for_mesh(mesh_obj)
        mesh_obj[ROLLBACK_PROP_KEY] = json.dumps(diff_payload, ensure_ascii=False)
        written = apply_diff_to_mesh(mesh_obj, arm_obj, diff_payload)
        context.view_layer.update()
        self.report(
            {"INFO"},
            f"Applied sparse diff to {written} vertex/vertices on '{mesh_obj.name}'. "
            "Use Ctrl+Z or 'Rollback Original Weights' to revert losslessly.",
        )
        return {"FINISHED"}


class HNSR_OT_RollbackWeights(bpy.types.Operator):
    """依据记录的 weights.diff 无损还原目标网格的所有原始权重。"""

    bl_idname = "hnsr.rollback_weights"
    bl_label = "Rollback Original Weights"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        mesh_obj = _resolve_target_mesh(context)
        if mesh_obj is None:
            self.report({"ERROR"}, "Select the target mesh to roll back.")
            return {"CANCELLED"}

        raw_diff = mesh_obj.get(ROLLBACK_PROP_KEY)
        if not raw_diff:
            self.report({"WARNING"}, f"No recorded rollback diff found on '{mesh_obj.name}'.")
            return {"CANCELLED"}

        diff_payload = json.loads(str(raw_diff))
        arm_obj = find_armature_for_mesh(mesh_obj)
        restored = rollback_diff_on_mesh(mesh_obj, arm_obj, diff_payload)
        context.view_layer.update()
        self.report({"INFO"}, f"Rolled back {restored} vertex/vertices on '{mesh_obj.name}' to original weights.")
        return {"FINISHED"}


class HNSR_OT_ExportDiff(bpy.types.Operator, ExportHelper):
    """导出稀疏 weights.diff JSON 补丁与修前修后完整审计指标。"""

    bl_idname = "hnsr.export_diff"
    bl_label = "Export weights.diff"
    filename_ext = ".diff"
    filter_glob: StringProperty(default="*.diff;*.json", options={"HIDDEN"})

    def invoke(self, context, event):
        self.filepath = "weights.diff"
        return super().invoke(context, event)

    def execute(self, context):
        if _SESSION.diff_payload is None:
            self.report({"ERROR"}, "No repair diff in session. Run Weight Repair first.")
            return {"CANCELLED"}
        saved = save_weights_diff(_SESSION.diff_payload, self.filepath)
        self.report({"INFO"}, f"Saved sparse weights.diff to {saved}")
        return {"FINISHED"}


class HNSR_OT_CleanPreview(bpy.types.Operator):
    """清理临时的并排对比预览副本网格。"""

    bl_idname = "hnsr.clean_preview"
    bl_label = "Remove Preview Copy"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        name = _SESSION.preview_mesh_name
        if not name:
            self.report({"INFO"}, "No active preview copy.")
            return {"FINISHED"}
        obj = context.scene.objects.get(name)
        if obj is not None:
            data = obj.data
            bpy.data.objects.remove(obj, do_unlink=True)
            if data is not None and data.users == 0:
                bpy.data.meshes.remove(data)
        _SESSION.preview_mesh_name = ""
        self.report({"INFO"}, f"Removed preview copy '{name}'.")
        return {"FINISHED"}


class HNSR_PT_MainPanel(bpy.types.Panel):
    bl_label = "HelloNeko Anti-Clipping v2"
    bl_idname = "HNSR_PT_main_panel"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "HelloNeko"

    def draw(self, context):
        layout = self.layout
        props = context.scene.hnsr_props

        box_target = layout.box()
        box_target.label(text="1. Rig, Collider & Poses", icon="ARMATURE_DATA")
        box_target.prop(props, "target_mesh")
        box_target.prop(props, "collider_mesh")
        box_target.prop(props, "repair_mode")
        box_target.prop(props, "pose_mode")
        if props.pose_mode == "FRAMES":
            box_target.prop(props, "frame_spec")
        row_lock = box_target.row(align=True)
        row_lock.prop(props, "lock_group_name")
        row_lock.operator("hnsr.mark_locked_vertices", text="", icon="LOCKED")

        box_diag = layout.box()
        box_diag.label(text="2. Auto Clipping & Island Scan", icon="VIEWZOOM")
        box_diag.prop(props, "cluster_mode")
        box_diag.prop(props, "expand_rings")
        box_diag.operator("hnsr.scan_collisions", icon="PLAY")

        box_solve = layout.box()
        box_solve.label(text="3. Weight Repair + Fallback + Mirror", icon="MOD_SKIN")
        box_solve.prop(props, "max_active_bones")
        box_solve.prop(props, "custom_bone_names")
        col_budget = box_solve.column(align=True)
        col_budget.prop(props, "time_budget_sec")
        col_budget.prop(props, "random_iterations")
        box_solve.operator("hnsr.run_repair", icon="SHADERFX")
        box_solve.operator("hnsr.mirror_weights_lr", icon="MOD_MIRROR")

        box_fb = layout.box()
        box_fb.label(text="Corrective Shape Key Fallback", icon="SHAPEKEY_DATA")
        row_fb = box_fb.row(align=True)
        row_fb.prop(props, "corrective_clearance_mm")
        row_fb.prop(props, "corrective_falloff_mm")
        box_fb.prop(props, "attach_corrective_driver")
        box_fb.operator("hnsr.bake_corrective_shapekey", icon="DRIVER")

        box_report = layout.box()
        status_icon = "INFO"
        if props.last_status in ("SOLVED", "CORRECTIVE_SOLVED"):
            status_icon = "CHECKMARK"
        elif props.last_status == "INFEASIBLE_NEED_HELPER_OR_SHAPEKEY":
            status_icon = "ERROR"
        elif props.last_status in ("PARTIAL_REDUCED", "CORRECTIVE_PARTIAL"):
            status_icon = "WARNING_LARGE"
        box_report.label(text=f"Status: {props.last_status}", icon=status_icon)
        box_report.label(text=props.last_summary)
        if props.last_recommendation:
            box_report.label(text=props.last_recommendation)

        box_apply = layout.box()
        box_apply.label(text="4. Lossless Preview, Diff & Undo", icon="FILE_REFRESH")
        row_prev = box_apply.row(align=True)
        row_prev.operator("hnsr.preview_side_by_side", icon="DUPLICATE")
        row_prev.operator("hnsr.clean_preview", text="", icon="TRASH")
        box_apply.prop(props, "allow_partial_apply")
        box_apply.operator("hnsr.apply_repair", icon="CHECKBOX_HLT")
        row_back = box_apply.row(align=True)
        row_back.operator("hnsr.rollback_weights", icon="LOOP_BACK")
        row_back.operator("hnsr.export_diff", icon="EXPORT")


CLASSES = (
    HNSR_Properties,
    HNSR_OT_MarkLockedVertices,
    HNSR_OT_ScanCollisions,
    HNSR_OT_RunRepair,
    HNSR_OT_BakeCorrectiveShapeKey,
    HNSR_OT_MirrorWeightsLR,
    HNSR_OT_PreviewSideBySide,
    HNSR_OT_ApplyRepair,
    HNSR_OT_RollbackWeights,
    HNSR_OT_ExportDiff,
    HNSR_OT_CleanPreview,
    HNSR_PT_MainPanel,
)


def register() -> None:
    for cls in CLASSES:
        bpy.utils.register_class(cls)
    bpy.types.Scene.hnsr_props = PointerProperty(type=HNSR_Properties)


def unregister() -> None:
    clear_session_state()
    if hasattr(bpy.types.Scene, "hnsr_props"):
        del bpy.types.Scene.hnsr_props
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)
