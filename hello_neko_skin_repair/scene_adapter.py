"""拼图 1：通用 Blender 骨架与网格适配器（彻底剥离 PMX 耦合）。

直接从 Blender 场景读取任意绑骨网格（支持 FBX / GLB / VRM / PMX / Rigify / Auto-Rig Pro）：
mesh.vertices、loop_triangles、vertex_groups、骨骼父子链以及真实的 pose_bone.matrix_channel。
"""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
from typing import Iterable, Sequence

import numpy as np


@dataclass(frozen=True)
class RigAssetSnapshot:
    """不可变的绑骨角色网格与采样姿态矩阵快照。"""

    mesh_name: str
    armature_name: str
    rest_verts: np.ndarray        # (V, 3) 骨架局部空间下的静止顶点坐标
    triangles: np.ndarray         # (T, 3) 三角化后的面片顶点索引
    bone_names: tuple[str, ...]   # 参与变形的骨骼名称列表（与权重和矩阵轴对齐）
    bone_parents: tuple[int, ...] # 各骨骼在 bone_names 中的父骨索引（根骨或非变形父骨为 -1）
    weights: np.ndarray           # (V, B) 归一化后的变形权重矩阵
    raw_weight_sums: np.ndarray   # (V,) 归一化前的原始变形权重行和
    pose_channels: np.ndarray     # (P, B, 4, 4) 每个姿态下真实的 pose_bone.matrix_channel
    pose_labels: tuple[str, ...]  # 各姿态的可读标签
    pose_frames: tuple[int | None, ...]  # 各姿态对应的帧号（当前视口姿态时也可记录当前帧）
    mesh_to_arm: np.ndarray       # (4, 4) 网格局部空间 -> 骨架局部空间的齐次变换矩阵
    arm_to_mesh: np.ndarray       # (4, 4) 骨架局部空间 -> 网格局部空间的逆变换矩阵
    locked_mask: np.ndarray       # (V,) 用户锁定顶点的布尔掩码
    asset_sha256: str             # 原始几何与权重的确定性 SHA-256 指纹
    preserve_volume: bool = False # Blender 骨架修改器是否启用了双四元数保体积（DQS）


def _detect_preserve_volume(mesh_obj, arm_obj) -> bool:
    for mod in mesh_obj.modifiers:
        if mod.type == "ARMATURE" and mod.object == arm_obj:
            return bool(getattr(mod, "use_deform_preserve_volume", False))
    return False


def compute_asset_sha256(
    rest_verts: np.ndarray,
    triangles: np.ndarray,
    bone_names: Sequence[str],
    weights: np.ndarray,
) -> str:
    """计算资产静止几何与权重的确定性 SHA-256 指纹，用于完整性核验。"""
    hasher = hashlib.sha256()
    hasher.update(np.ascontiguousarray(rest_verts, dtype=np.float64).tobytes())
    hasher.update(np.ascontiguousarray(triangles, dtype=np.int32).tobytes())
    hasher.update("\0".join(bone_names).encode("utf-8"))
    hasher.update(np.ascontiguousarray(np.round(weights, 8), dtype=np.float64).tobytes())
    return hasher.hexdigest()


def find_armature_for_mesh(mesh_obj):
    """自动查找驱动该网格的 Blender 骨架对象。"""
    for mod in mesh_obj.modifiers:
        if mod.type == "ARMATURE" and mod.object is not None and mod.object.type == "ARMATURE":
            return mod.object
    if mesh_obj.parent is not None and mesh_obj.parent.type == "ARMATURE":
        return mesh_obj.parent
    raise ValueError(f"Mesh '{mesh_obj.name}' has no valid Armature modifier or parent Armature.")


def read_rest_geometry(mesh_obj, arm_obj) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """读取对齐到骨架局部空间的静止顶点坐标与三角化面片索引。"""
    mesh = mesh_obj.data
    n_verts = len(mesh.vertices)
    if n_verts == 0:
        raise ValueError(f"Mesh '{mesh_obj.name}' has no vertices.")

    raw_co = np.empty(n_verts * 3, dtype=np.float32)
    mesh.vertices.foreach_get("co", raw_co)
    local_verts = raw_co.reshape(n_verts, 3).astype(np.float64)

    mesh_to_arm = np.asarray(
        arm_obj.matrix_world.inverted() @ mesh_obj.matrix_world,
        dtype=np.float64,
    )
    arm_to_mesh = np.linalg.inv(mesh_to_arm)
    rest_verts = local_verts @ mesh_to_arm[:3, :3].T + mesh_to_arm[:3, 3]

    mesh.calc_loop_triangles()
    n_tris = len(mesh.loop_triangles)
    if n_tris == 0:
        raise ValueError(f"Mesh '{mesh_obj.name}' has no triangles.")
    raw_tris = np.empty(n_tris * 3, dtype=np.int32)
    mesh.loop_triangles.foreach_get("vertices", raw_tris)
    triangles = raw_tris.reshape(n_tris, 3)

    return rest_verts, triangles, mesh_to_arm, arm_to_mesh


def read_deform_weights(
    mesh_obj,
    arm_obj,
    lock_group_name: str | None = None,
    lock_threshold: float = 0.5,
) -> tuple[tuple[str, ...], tuple[int, ...], np.ndarray, np.ndarray, np.ndarray]:
    """读取变形骨骼列表、父子索引、归一化权重矩阵、原始权重和与锁区掩码。"""
    deform_bones = [bone for bone in arm_obj.data.bones if bone.use_deform]
    if not deform_bones:
        raise ValueError(f"Armature '{arm_obj.name}' has no deform bones (use_deform=True).")

    bone_names = tuple(bone.name for bone in deform_bones)
    name_to_col = {name: idx for idx, name in enumerate(bone_names)}
    bone_parents = tuple(
        name_to_col.get(bone.parent.name, -1) if bone.parent is not None else -1
        for bone in deform_bones
    )

    n_verts = len(mesh_obj.data.vertices)
    n_bones = len(bone_names)
    weights = np.zeros((n_verts, n_bones), dtype=np.float64)
    locked_mask = np.zeros(n_verts, dtype=bool)

    vg_to_col = {
        vg.index: name_to_col[vg.name]
        for vg in mesh_obj.vertex_groups
        if vg.name in name_to_col
    }
    lock_vg_index = None
    if lock_group_name:
        lock_vg = mesh_obj.vertex_groups.get(lock_group_name)
        if lock_vg is not None:
            lock_vg_index = lock_vg.index

    for vertex in mesh_obj.data.vertices:
        v_idx = vertex.index
        for elem in vertex.groups:
            g_idx = elem.group
            col = vg_to_col.get(g_idx)
            if col is not None and elem.weight > 0.0:
                weights[v_idx, col] = float(elem.weight)
            if lock_vg_index is not None and g_idx == lock_vg_index and elem.weight >= lock_threshold:
                locked_mask[v_idx] = True

    raw_sums = weights.sum(axis=1)
    nonzero = raw_sums > 1e-12
    weights[nonzero] /= raw_sums[nonzero, None]
    return bone_names, bone_parents, weights, raw_sums, locked_mask


def sample_pose_channels(
    scene,
    arm_obj,
    bone_names: Sequence[str],
    frames: Sequence[int] | None = None,
    view_layer=None,
) -> tuple[np.ndarray, tuple[str, ...], tuple[int | None, ...]]:
    """采样当前视口姿态或指定时间轴多帧的真实 pose_bone.matrix_channel 矩阵。"""
    n_bones = len(bone_names)

    def _read_current() -> np.ndarray:
        mats = np.empty((n_bones, 4, 4), dtype=np.float64)
        pose_bones = arm_obj.pose.bones
        for idx, name in enumerate(bone_names):
            mats[idx] = np.asarray(pose_bones[name].matrix_channel, dtype=np.float64)
        return mats

    if frames is None or len(frames) == 0:
        if view_layer is not None:
            view_layer.update()
        channels = _read_current()[None, :, :, :]
        cur_frame = int(scene.frame_current)
        return channels, (f"current_f{cur_frame}",), (cur_frame,)

    unique_frames = [int(f) for f in frames]
    orig_frame = int(scene.frame_current)
    channels = np.empty((len(unique_frames), n_bones, 4, 4), dtype=np.float64)
    labels = []
    try:
        for i, frame in enumerate(unique_frames):
            scene.frame_set(frame)
            if view_layer is not None:
                view_layer.update()
            channels[i] = _read_current()
            labels.append(f"frame_{frame}")
    finally:
        scene.frame_set(orig_frame)
        if view_layer is not None:
            view_layer.update()

    return channels, tuple(labels), tuple(unique_frames)


def capture_rig_snapshot(
    scene,
    mesh_obj,
    arm_obj=None,
    frames: Sequence[int] | None = None,
    lock_group_name: str | None = None,
    lock_threshold: float = 0.5,
    view_layer=None,
) -> RigAssetSnapshot:
    """采集任意 Blender 绑骨角色的完整不可变快照。"""
    if mesh_obj.type != "MESH":
        raise ValueError(f"Expected a MESH object, got '{mesh_obj.name}' ({mesh_obj.type}).")
    if arm_obj is None:
        arm_obj = find_armature_for_mesh(mesh_obj)

    rest_verts, triangles, mesh_to_arm, arm_to_mesh = read_rest_geometry(mesh_obj, arm_obj)
    bone_names, bone_parents, weights, raw_sums, locked_mask = read_deform_weights(
        mesh_obj,
        arm_obj,
        lock_group_name=lock_group_name,
        lock_threshold=lock_threshold,
    )
    pose_channels, pose_labels, pose_frames = sample_pose_channels(
        scene,
        arm_obj,
        bone_names,
        frames=frames,
        view_layer=view_layer,
    )
    sha256 = compute_asset_sha256(rest_verts, triangles, bone_names, weights)
    return RigAssetSnapshot(
        mesh_name=mesh_obj.name,
        armature_name=arm_obj.name,
        rest_verts=rest_verts,
        triangles=triangles,
        bone_names=bone_names,
        bone_parents=bone_parents,
        weights=weights,
        raw_weight_sums=raw_sums,
        pose_channels=pose_channels,
        pose_labels=pose_labels,
        pose_frames=pose_frames,
        mesh_to_arm=mesh_to_arm,
        arm_to_mesh=arm_to_mesh,
        locked_mask=locked_mask,
        asset_sha256=sha256,
        preserve_volume=_detect_preserve_volume(mesh_obj, arm_obj),
    )


def capture_collider_snapshot(
    scene,
    collider_obj,
    target_snapshot: RigAssetSnapshot,
    arm_obj=None,
    view_layer=None,
) -> RigAssetSnapshot:
    """采集与目标网格共用骨架与采样帧的碰撞体网格（如身体素体）快照。"""
    if collider_obj.type != "MESH":
        raise ValueError(f"Expected collider MESH object, got '{collider_obj.name}' ({collider_obj.type}).")
    if arm_obj is None:
        arm_obj = find_armature_for_mesh(collider_obj)

    rest_verts, triangles, mesh_to_arm, arm_to_mesh = read_rest_geometry(collider_obj, arm_obj)
    # 当共用同一骨架时，将碰撞体权重列严格对齐到 target_snapshot.bone_names
    target_bones = target_snapshot.bone_names
    name_to_col = {name: idx for idx, name in enumerate(target_bones)}
    n_verts = len(collider_obj.data.vertices)
    weights = np.zeros((n_verts, len(target_bones)), dtype=np.float64)
    vg_to_col = {
        vg.index: name_to_col[vg.name]
        for vg in collider_obj.vertex_groups
        if vg.name in name_to_col
    }
    for vertex in collider_obj.data.vertices:
        v_idx = vertex.index
        for elem in vertex.groups:
            col = vg_to_col.get(elem.group)
            if col is not None and elem.weight > 0.0:
                weights[v_idx, col] = float(elem.weight)

    raw_sums = weights.sum(axis=1)
    nonzero = raw_sums > 1e-12
    weights[nonzero] /= raw_sums[nonzero, None]

    # 同一骨架直接复用采样通道矩阵，否则按帧重新采样
    if arm_obj.name == target_snapshot.armature_name:
        pose_channels = target_snapshot.pose_channels
        pose_labels = target_snapshot.pose_labels
        pose_frames = target_snapshot.pose_frames
    else:
        frames = [f for f in target_snapshot.pose_frames if f is not None]
        pose_channels, pose_labels, pose_frames = sample_pose_channels(
            scene, arm_obj, target_bones, frames=frames or None, view_layer=view_layer
        )

    sha256 = compute_asset_sha256(rest_verts, triangles, target_bones, weights)
    return RigAssetSnapshot(
        mesh_name=collider_obj.name,
        armature_name=arm_obj.name,
        rest_verts=rest_verts,
        triangles=triangles,
        bone_names=target_bones,
        bone_parents=target_snapshot.bone_parents,
        weights=weights,
        raw_weight_sums=raw_sums,
        pose_channels=pose_channels,
        pose_labels=pose_labels,
        pose_frames=pose_frames,
        mesh_to_arm=mesh_to_arm,
        arm_to_mesh=arm_to_mesh,
        locked_mask=np.zeros(n_verts, dtype=bool),
        asset_sha256=sha256,
        preserve_volume=_detect_preserve_volume(collider_obj, arm_obj),
    )


def write_weights_to_mesh(
    mesh_obj,
    bone_names: Sequence[str],
    weights: np.ndarray,
    vertex_indices: Iterable[int] | None = None,
    prune_threshold: float = 1e-7,
) -> int:
    """仅将变形权重写回目标顶点（不触碰区域外顶点与非变形顶点组），返回写入顶点数。"""
    if vertex_indices is None:
        verts = np.arange(len(mesh_obj.data.vertices), dtype=np.int32)
    else:
        verts = np.unique(np.asarray(list(vertex_indices), dtype=np.int32))
    if len(verts) == 0:
        return 0

    verts_list = verts.tolist()
    for col, name in enumerate(bone_names):
        col_vals = weights[verts, col]
        vg = mesh_obj.vertex_groups.get(name)
        has_positive = bool(np.any(col_vals > prune_threshold))
        if vg is None:
            if not has_positive:
                continue
            vg = mesh_obj.vertex_groups.new(name=name)

        # 先清除目标顶点在当前变形组中的旧权重
        vg.remove(verts_list)
        if has_positive:
            pos_mask = col_vals > prune_threshold
            for v_idx, val in zip(verts[pos_mask].tolist(), col_vals[pos_mask].tolist()):
                vg.add([v_idx], float(val), "REPLACE")

    return len(verts_list)


def evaluate_mesh_verts_arm_space(depsgraph, mesh_obj, arm_obj) -> np.ndarray:
    """通过 Blender 依赖图求值真实变形网格，并将顶点转换到骨架局部空间。"""
    eval_obj = mesh_obj.evaluated_get(depsgraph)
    eval_mesh = eval_obj.to_mesh()
    try:
        n_verts = len(eval_mesh.vertices)
        raw_co = np.empty(n_verts * 3, dtype=np.float32)
        eval_mesh.vertices.foreach_get("co", raw_co)
        local_verts = raw_co.reshape(n_verts, 3).astype(np.float64)
    finally:
        eval_obj.to_mesh_clear()

    mesh_to_arm = np.asarray(
        arm_obj.matrix_world.inverted() @ eval_obj.matrix_world,
        dtype=np.float64,
    )
    return local_verts @ mesh_to_arm[:3, :3].T + mesh_to_arm[:3, 3]


def create_preview_duplicate(
    context,
    mesh_obj,
    name_suffix: str = "_HNSR_Preview",
    offset_x: float | None = None,
):
    """创建与原网格并排摆放的无损副本，用于修前修后直观对比预览。"""
    preview_name = f"{mesh_obj.name}{name_suffix}"
    existing = context.scene.objects.get(preview_name)
    if existing is not None:
        old_data = existing.data
        context.collection.objects.unlink(existing) if existing.name in context.collection.objects else None
        import bpy
        bpy.data.objects.remove(existing, do_unlink=True)
        if old_data is not None and old_data.users == 0:
            bpy.data.meshes.remove(old_data)

    dup = mesh_obj.copy()
    dup.data = mesh_obj.data.copy()
    dup.name = preview_name
    context.collection.objects.link(dup)

    if offset_x is None:
        bbox_xs = [corner[0] for corner in mesh_obj.bound_box]
        width = max(bbox_xs) - min(bbox_xs) if bbox_xs else 1.0
        scale_x = abs(mesh_obj.scale.x) if abs(mesh_obj.scale.x) > 1e-6 else 1.0
        offset_x = max(width * scale_x * 1.15, 0.35)

    dup.location = (
        mesh_obj.location.x + float(offset_x),
        mesh_obj.location.y,
        mesh_obj.location.z,
    )
    return dup
