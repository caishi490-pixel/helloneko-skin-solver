"""野生 AI 粗模一键净化与跨素体防穿模穿衣 + 置信度图扩散绑骨模块。

将 10 万至 50 万面的野生 AI 生成三角网粗模（Rodin / Tripo / Meshy / 混元 3D）
一键转化为干净、符合实时引擎预算、并贴合任意绑骨素体的可动画服装资产（零骨骼名硬编码）。
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
import time

import numpy as np

from .auto_diagnose import build_vertex_adjacency
from .inter_object_clip import compute_triangle_and_vertex_normals
from .scene_adapter import (
    find_armature_for_mesh,
    read_deform_weights,
    read_rest_geometry,
    write_weights_to_mesh,
)

try:
    import bmesh
    import bpy
    from mathutils.bvhtree import BVHTree as _BlenderBVHTree
except ImportError:
    bmesh = None
    bpy = None
    _BlenderBVHTree = None


@dataclass(frozen=True)
class CleanupReport:
    verts_before: int
    faces_before: int
    verts_after: int
    faces_after: int
    removed_floating_islands: int
    removed_loose_verts: int
    non_manifold_edges_after: int
    decimated: bool
    elapsed_sec: float


@dataclass(frozen=True)
class AutoFitBindReport:
    garment_verts: int
    pushed_rest_verts: int
    max_rest_push_mm: float
    anchor_verts: int
    diffused_verts: int
    active_bone_count: int
    max_influences_per_vert: int
    elapsed_sec: float


def limit_weights_top_k(weights: np.ndarray, max_influences: int = 4, min_weight: float = 1e-4) -> np.ndarray:
    """强制执行游戏引擎蒙皮预算（每顶点最多受 max_influences 根骨影响，并严格归一化）。"""
    w = np.maximum(np.asarray(weights, dtype=np.float64), 0.0)
    n_verts, n_bones = w.shape
    if n_bones <= max_influences:
        out = w.copy()
    else:
        top_cols = np.argsort(-w, axis=1, kind="stable")[:, :max_influences]
        out = np.zeros_like(w)
        np.put_along_axis(out, top_cols, np.take_along_axis(w, top_cols, axis=1), axis=1)

    out[out < min_weight] = 0.0
    totals = out.sum(axis=1, keepdims=True)
    nonzero = totals[:, 0] > 1e-12
    out[nonzero] /= totals[nonzero]
    # 若剪枝导致整行归零，回退保留原始最强骨骼权重 1.0
    zeroed = (~nonzero) & (w.sum(axis=1) > 1e-12)
    if np.any(zeroed):
        best_col = np.argmax(w[zeroed], axis=1)
        out[np.flatnonzero(zeroed), best_col] = 1.0
    return out


def barycentric_weights_for_points(points: np.ndarray, tri_verts: np.ndarray) -> np.ndarray:
    """向量化计算空间点在对应三角形上的重心坐标。"""
    a = tri_verts[:, 1] - tri_verts[:, 0]
    b = tri_verts[:, 2] - tri_verts[:, 0]
    p = points - tri_verts[:, 0]
    aa = np.sum(a * a, axis=1)
    bb = np.sum(b * b, axis=1)
    ab = np.sum(a * b, axis=1)
    pa = np.sum(p * a, axis=1)
    pb = np.sum(p * b, axis=1)
    det = np.maximum(aa * bb - ab * ab, 1e-24)
    v = (bb * pa - ab * pb) / det
    w = (aa * pb - ab * pa) / det
    u = 1.0 - v - w
    bary = np.maximum(np.stack((u, v, w), axis=1), 0.0)
    sums = np.maximum(bary.sum(axis=1, keepdims=True), 1e-12)
    return bary / sums


def diffuse_weights_on_graph(
    triangles: np.ndarray,
    n_verts: int,
    anchor_weights: np.ndarray,
    anchor_confidence: np.ndarray,
    iterations: int = 48,
) -> np.ndarray:
    """在衣物网格图上执行拉普拉斯扩散，从高置信度贴身锚点平滑填充悬空/宽袖区域权重。"""
    n_bones = anchor_weights.shape[1]
    edges_u = np.concatenate([triangles[:, 0], triangles[:, 1], triangles[:, 2]])
    edges_v = np.concatenate([triangles[:, 1], triangles[:, 2], triangles[:, 0]])
    src = np.concatenate([edges_u, edges_v])
    dst = np.concatenate([edges_v, edges_u])
    deg = np.maximum(np.bincount(src, minlength=n_verts).astype(np.float64), 1.0)

    conf = np.clip(anchor_confidence, 0.0, 1.0)
    w = anchor_weights.copy()
    # 用已锚定顶点的均值初始化未锚定顶点，防止分离孤岛出现全零权重
    anchored = conf > 0.0
    if np.any(anchored) and not np.all(anchored):
        mean_w = anchor_weights[anchored].mean(axis=0)
        mean_w /= max(float(mean_w.sum()), 1e-12)
        w[~anchored] = mean_w

    for _ in range(max(1, int(iterations))):
        acc = np.zeros((n_verts, n_bones), dtype=np.float64)
        np.add.at(acc, src, w[dst])
        avg = acc / deg[:, None]
        w = conf[:, None] * anchor_weights + (1.0 - conf[:, None]) * avg
        row_s = w.sum(axis=1, keepdims=True)
        good = row_s[:, 0] > 1e-12
        w[good] /= row_s[good]
    return w


def cleanup_raw_ai_mesh(
    mesh_obj,
    merge_distance: float = 1e-4,
    min_island_face_ratio: float = 0.015,
    target_max_faces: int = 18000,
    recalc_normals: bool = True,
) -> CleanupReport:
    """在 Blender 中净化野生 AI 粗模：焊接重顶点、剔除浮空碎块、重算外法线并按目标面数智能降面。"""
    if bpy is None or bmesh is None:
        raise RuntimeError("cleanup_raw_ai_mesh requires Blender (bpy/bmesh).")
    t0 = time.perf_counter()
    mesh = mesh_obj.data
    verts_before = len(mesh.vertices)
    faces_before = len(mesh.polygons)

    bm = bmesh.new()
    bm.from_mesh(mesh)
    bm.verts.ensure_lookup_table()
    bm.edges.ensure_lookup_table()
    bm.faces.ensure_lookup_table()

    # 1) 焊接重合顶点并溶解退化零面积面/短边
    if merge_distance > 0.0:
        bmesh.ops.remove_doubles(bm, verts=bm.verts[:], dist=float(merge_distance))
    bmesh.ops.dissolve_degenerate(bm, dist=1e-6, edges=bm.edges[:])

    # 2) 删除游离孤立顶点与线边
    loose_v = [v for v in bm.verts if not v.link_faces]
    removed_loose = len(loose_v)
    if loose_v:
        bmesh.ops.delete(bm, geom=loose_v, context="VERTS")

    # 3) 剔除 AI 生成模型常见的微小漂浮噪点碎块
    bm.faces.ensure_lookup_table()
    total_f = len(bm.faces)
    removed_islands = 0
    if total_f > 0 and min_island_face_ratio > 0.0:
        visited = set()
        islands: list[list] = []
        for f in bm.faces:
            if f.index in visited:
                continue
            comp = []
            q = deque([f])
            visited.add(f.index)
            while q:
                cur = q.popleft()
                comp.append(cur)
                for e in cur.edges:
                    for nf in e.link_faces:
                        if nf.index not in visited:
                            visited.add(nf.index)
                            q.append(nf)
            islands.append(comp)

        if len(islands) > 1:
            largest_size = max(len(c) for c in islands)
            min_keep = max(4, int(largest_size * float(min_island_face_ratio)))
            debris_faces = []
            for comp in islands:
                if len(comp) < min_keep:
                    debris_faces.extend(comp)
                    removed_islands += 1
            if debris_faces:
                bmesh.ops.delete(bm, geom=debris_faces, context="FACES")
                # 同步清理删面后新产生的孤立顶点
                orphan_v = [v for v in bm.verts if not v.link_faces]
                if orphan_v:
                    removed_loose += len(orphan_v)
                    bmesh.ops.delete(bm, geom=orphan_v, context="VERTS")

    # 4) 重新计算一致向外的面片法线
    if recalc_normals and len(bm.faces) > 0:
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])

    bm.to_mesh(mesh)
    bm.free()
    mesh.update()

    # 5) 当野生 AI 粗模面数超出引擎预算时，自动执行保形塌陷降面
    decimated = False
    if target_max_faces > 0 and len(mesh.polygons) > target_max_faces:
        ratio = max(0.01, min(0.99, float(target_max_faces) / float(len(mesh.polygons))))
        mod = mesh_obj.modifiers.new(name="_HNSR_AutoDecimate", type="DECIMATE")
        mod.decimate_type = "COLLAPSE"
        mod.ratio = ratio
        mod.use_collapse_triangulate = False
        deps = bpy.context.evaluated_depsgraph_get()
        eval_obj = mesh_obj.evaluated_get(deps)
        new_mesh = bpy.data.meshes.new_from_object(eval_obj)
        old_mesh = mesh_obj.data
        mesh_obj.modifiers.remove(mod)
        mesh_obj.data = new_mesh
        if old_mesh.users == 0:
            bpy.data.meshes.remove(old_mesh)
        mesh = mesh_obj.data
        decimated = True

    # 终检真正有害的非流形边（排除正常的开放边界边）
    bm_check = bmesh.new()
    bm_check.from_mesh(mesh)
    nm_edges = sum(
        1 for e in bm_check.edges
        if len(e.link_faces) == 0 or len(e.link_faces) > 2 or (len(e.link_faces) == 2 and not e.is_contiguous)
    )
    bm_check.free()

    return CleanupReport(
        verts_before=verts_before,
        faces_before=faces_before,
        verts_after=len(mesh.vertices),
        faces_after=len(mesh.polygons),
        removed_floating_islands=removed_islands,
        removed_loose_verts=removed_loose,
        non_manifold_edges_after=nm_edges,
        decimated=decimated,
        elapsed_sec=time.perf_counter() - t0,
    )


def autofit_and_bind_garment_to_body(
    garment_obj,
    body_obj,
    arm_obj=None,
    rest_clearance_mm: float = 2.5,
    max_transfer_dist_mm: float = 45.0,
    min_normal_dot: float = 0.20,
    diffusion_iters: int = 48,
    max_influences: int = 4,
    auto_align_bbox: bool = False,
) -> AutoFitBindReport:
    """将净化后的服装自动穿到任意绑骨素体上（静止 0 穿模推离 + 置信度图扩散绑骨）。"""
    if bpy is None or _BlenderBVHTree is None:
        raise RuntimeError("autofit_and_bind_garment_to_body requires Blender (bpy/BVHTree).")
    t0 = time.perf_counter()
    if arm_obj is None:
        arm_obj = find_armature_for_mesh(body_obj)

    # 确保服装挂有指向素体骨架的 Armature 修改器
    has_arm_mod = any(m.type == "ARMATURE" and m.object == arm_obj for m in garment_obj.modifiers)
    if not has_arm_mod:
        mod = garment_obj.modifiers.new(name="Armature", type="ARMATURE")
        mod.object = arm_obj
        mod.use_deform_preserve_volume = False

    # 可选包围盒尺度与位置粗对齐（针对未对齐尺寸的野生 AI 服装粗模）
    if auto_align_bbox:
        g_world = np.array([tuple(garment_obj.matrix_world @ v.co) for v in garment_obj.data.vertices], dtype=np.float64)
        b_world = np.array([tuple(body_obj.matrix_world @ v.co) for v in body_obj.data.vertices], dtype=np.float64)
        g_h = max(float(g_world[:, 2].max() - g_world[:, 2].min()), 1e-4)
        b_h = max(float(b_world[:, 2].max() - b_world[:, 2].min()), 1e-4)
        # 若高度严重失配，按素体身高 60% 做自动比例缩放
        if g_h > b_h * 1.6 or g_h < b_h * 0.15:
            scale_fac = (b_h * 0.60) / g_h
            garment_obj.scale = tuple(s * scale_fac for s in garment_obj.scale)
            bpy.context.view_layer.update()
            g_world = np.array([tuple(garment_obj.matrix_world @ v.co) for v in garment_obj.data.vertices], dtype=np.float64)
        # 若中心严重偏移，将 X/Y 对齐素体中轴并将高度对准躯干区间
        b_center = b_world.mean(axis=0)
        g_center = g_world.mean(axis=0)
        if np.linalg.norm(g_center - b_center) > b_h * 0.45:
            shift = np.array([
                b_center[0] - g_center[0],
                b_center[1] - g_center[1],
                (b_world[:, 2].min() + b_h * 0.55) - g_center[2],
            ])
            garment_obj.location = (
                garment_obj.location.x + float(shift[0]),
                garment_obj.location.y + float(shift[1]),
                garment_obj.location.z + float(shift[2]),
            )
            bpy.context.view_layer.update()

    g_rest, g_tris, _, g_arm_to_mesh = read_rest_geometry(garment_obj, arm_obj)
    b_rest, b_tris, _, _ = read_rest_geometry(body_obj, arm_obj)
    bone_names, _, b_weights, _, _ = read_deform_weights(body_obj, arm_obj)

    _, g_v_norms = compute_triangle_and_vertex_normals(g_rest, g_tris)
    b_bvh = _BlenderBVHTree.FromPolygons(b_rest.tolist(), b_tris.tolist(), all_triangles=True, epsilon=0.0)

    # 1) 静止姿态防穿模推离：将落入素体内部的服装顶点沿身体外法线平滑推出安全间隙
    clearance_m = float(rest_clearance_mm) / 1000.0
    push_deltas = np.zeros_like(g_rest, dtype=np.float64)
    pushed_count = 0
    max_push_mm = 0.0

    for i, pt in enumerate(g_rest.tolist()):
        loc, b_norm, f_idx, dist = b_bvh.find_nearest(pt, 0.04)
        if f_idx is None:
            continue
        bn = np.array((b_norm[0], b_norm[1], b_norm[2]), dtype=np.float64)
        gp = g_rest[i]
        bp = np.array((loc[0], loc[1], loc[2]), dtype=np.float64)
        signed = float(np.dot(gp - bp, bn))
        if signed < clearance_m and float(np.dot(g_v_norms[i], bn)) > -0.25:
            needed = min(clearance_m - signed, 0.025)
            push_deltas[i] = bn * needed
            pushed_count += 1
            max_push_mm = max(max_push_mm, needed * 1000.0)

    if pushed_count > 0:
        # 沿服装邻接边轻度平滑推出位移，保持表面顺滑无突兀台阶
        adj = build_vertex_adjacency(g_tris, len(g_rest))
        pushed_ids = np.flatnonzero(np.linalg.norm(push_deltas, axis=1) > 1e-8)
        for _ in range(2):
            nxt = push_deltas.copy()
            for v in pushed_ids.tolist():
                nbs = adj[v]
                if nbs:
                    nxt[v] = 0.65 * push_deltas[v] + 0.35 * np.mean(push_deltas[list(nbs)], axis=0)
            push_deltas = nxt
        g_rest = g_rest + push_deltas
        local_co = g_rest @ g_arm_to_mesh[:3, :3].T + g_arm_to_mesh[:3, 3]
        garment_obj.data.vertices.foreach_set("co", local_co.astype(np.float32).ravel())
        garment_obj.data.update()

    # 2) 基于表面距离与法线一致性的置信度重心权重迁移 + 图拉普拉斯扩散
    max_dist_m = float(max_transfer_dist_mm) / 1000.0
    n_g = len(g_rest)
    n_bones = len(bone_names)
    anchor_w = np.zeros((n_g, n_bones), dtype=np.float64)
    anchor_conf = np.zeros(n_g, dtype=np.float64)

    hit_ids = []
    hit_pts = []
    hit_faces = []
    hit_dists = []
    hit_dots = []

    for i, pt in enumerate(g_rest.tolist()):
        loc, b_norm, f_idx, dist = b_bvh.find_nearest(pt, max_dist_m)
        if f_idx is None:
            continue
        dot = float(g_v_norms[i, 0] * b_norm[0] + g_v_norms[i, 1] * b_norm[1] + g_v_norms[i, 2] * b_norm[2])
        if dot < min_normal_dot:
            continue
        hit_ids.append(i)
        hit_pts.append((loc[0], loc[1], loc[2]))
        hit_faces.append(int(f_idx))
        hit_dists.append(float(dist))
        hit_dots.append(dot)

    if hit_ids:
        h_ids = np.asarray(hit_ids, dtype=np.int32)
        h_pts = np.asarray(hit_pts, dtype=np.float64)
        h_faces = b_tris[np.asarray(hit_faces, dtype=np.int32)]
        h_dists = np.asarray(hit_dists, dtype=np.float64)
        h_dots = np.asarray(hit_dots, dtype=np.float64)

        bary = barycentric_weights_for_points(h_pts, b_rest[h_faces])
        interp_w = np.einsum("ij,ijk->ik", bary, b_weights[h_faces])
        w_sum = interp_w.sum(axis=1)
        valid = w_sum > 1e-6
        if np.any(valid):
            v_ids = h_ids[valid]
            anchor_w[v_ids] = interp_w[valid] / w_sum[valid, None]
            dist_term = 1.0 - 0.65 * (h_dists[valid] / max(max_dist_m, 1e-6)) ** 2
            norm_term = 0.5 + 0.5 * np.clip((h_dots[valid] - min_normal_dot) / max(1.0 - min_normal_dot, 1e-6), 0.0, 1.0)
            anchor_conf[v_ids] = np.clip(dist_term * norm_term, 0.05, 1.0)
    else:
        # 回退策略：若服装法线反转导致无匹配，则直接按最近素体顶点建立初始锚点
        for i, pt in enumerate(g_rest.tolist()):
            loc, _, f_idx, _ = b_bvh.find_nearest(pt)
            if f_idx is not None:
                v0 = int(b_tris[int(f_idx), 0])
                anchor_w[i] = b_weights[v0]
                anchor_conf[i] = 0.5

    diffused_w = diffuse_weights_on_graph(g_tris, n_g, anchor_w, anchor_conf, iterations=diffusion_iters)
    final_w = limit_weights_top_k(diffused_w, max_influences=max_influences)

    # 将干净的 <=4 骨权重写回服装顶点组
    write_weights_to_mesh(garment_obj, bone_names, final_w)

    active_bones = int(np.count_nonzero(np.any(final_w > 1e-6, axis=0)))
    max_inf = int(np.max(np.count_nonzero(final_w > 1e-6, axis=1))) if n_g else 0
    anchor_cnt = int(np.count_nonzero(anchor_conf > 0.0))

    return AutoFitBindReport(
        garment_verts=n_g,
        pushed_rest_verts=pushed_count,
        max_rest_push_mm=max_push_mm,
        anchor_verts=anchor_cnt,
        diffused_verts=n_g - anchor_cnt,
        active_bone_count=active_bones,
        max_influences_per_vert=max_inf,
        elapsed_sec=time.perf_counter() - t0,
    )
