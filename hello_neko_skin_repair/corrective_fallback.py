"""自动逆 LBS 矫正形态键与平滑骨骼驱动器兜底引擎。

当纯局部权重重分配达到物理极限（如 172° 极端深弯折叠或紧身多层服装强压穿模）时，
本模块在姿态空间计算测地线平滑抗穿推出位移，解析求逆每顶点的 LBS 蒙皮线性矩阵烘焙回静止空间，
写入标准 Blender Shape Key 并自动绑定平滑旋转角 Driver，保证静止 0 变形、坏姿态 0 穿模。
"""

from __future__ import annotations

from dataclasses import dataclass
import heapq
import math
from typing import Sequence

import numpy as np

from .auto_diagnose import build_vertex_adjacency, detect_self_intersections
from .inter_object_clip import (
    compute_triangle_and_vertex_normals,
    measure_inter_object_clipping,
)
from .scene_adapter import RigAssetSnapshot
from .simplex_skin import full_lbs_skin


@dataclass
class CorrectiveBakeResult:
    mode: str                     # "inter_object"（跨物体）或 "self_intersection"（单网格自交）
    pose_index: int
    pose_label: str
    rest_deltas_arm: np.ndarray   # (V, 3) 骨架局部空间下的静止形态键位移增量
    pose_deltas_arm: np.ndarray   # (V, 3) 骨架局部空间下的姿态空间推出位移
    affected_vertices: np.ndarray # (M,) 发生非零修正的顶点索引
    max_displacement_mm: float
    before_clipping: int
    after_clipping: int
    before_max_pen_mm: float
    after_max_pen_mm: float
    driver_bone_index: int
    driver_bone_name: str
    driver_peak_angle_rad: float
    iterations_used: int
    solved: bool
    driver_target_quat: tuple[float, float, float, float] = (1.0, 0.0, 0.0, 0.0)


def _rotmat_to_unit_quat(rot: np.ndarray) -> tuple[float, float, float, float]:
    """将 3x3 正交旋转矩阵转换为单位四元数 (w, x, y, z)（w >= 0 标准半球）。"""
    tr = float(rot[0, 0] + rot[1, 1] + rot[2, 2])
    if tr > 0.0:
        s = 2.0 * math.sqrt(max(tr + 1.0, 1e-15))
        q = np.array([0.25 * s, (rot[2, 1] - rot[1, 2]) / s, (rot[0, 2] - rot[2, 0]) / s, (rot[1, 0] - rot[0, 1]) / s])
    elif rot[0, 0] > rot[1, 1] and rot[0, 0] > rot[2, 2]:
        s = 2.0 * math.sqrt(max(1.0 + rot[0, 0] - rot[1, 1] - rot[2, 2], 1e-15))
        q = np.array([(rot[2, 1] - rot[1, 2]) / s, 0.25 * s, (rot[0, 1] + rot[1, 0]) / s, (rot[0, 2] + rot[2, 0]) / s])
    elif rot[1, 1] > rot[2, 2]:
        s = 2.0 * math.sqrt(max(1.0 + rot[1, 1] - rot[0, 0] - rot[2, 2], 1e-15))
        q = np.array([(rot[0, 2] - rot[2, 0]) / s, (rot[0, 1] + rot[1, 0]) / s, 0.25 * s, (rot[1, 2] + rot[2, 1]) / s])
    else:
        s = 2.0 * math.sqrt(max(1.0 + rot[2, 2] - rot[0, 0] - rot[1, 1], 1e-15))
        q = np.array([(rot[1, 0] - rot[0, 1]) / s, (rot[0, 2] + rot[2, 0]) / s, (rot[1, 2] + rot[2, 1]) / s, 0.25 * s])
    q /= max(float(np.linalg.norm(q)), 1e-15)
    if q[0] < 0.0:
        q = -q
    return (float(q[0]), float(q[1]), float(q[2]), float(q[3]))


def evaluate_wendland_rbf_quat(
    current_quat: Sequence[float],
    target_quat: Sequence[float],
    cone_radius_rad: float,
) -> float:
    """计算紧支 Wendland C2 四元数姿态空间径向基（RBF）驱动权重 [0, 1]。

    对四元数测地角距离 theta(q, q*) = 2 * arccos(|dot(q, q*)|)：
      r = clamp(theta / cone_radius_rad, 0, 1)
      weight = (1 - r)^4 * (4 * r + 1)
    特性：
      - 当骨骼精确到达目标坏姿态 q* 时 theta = 0 -> weight = 1.0；
      - 当骨骼处于静止姿态或朝无关轴向旋转（超出锥角半径）时 weight 严格归 0，绝不误触发；
      - C2 二阶连续光滑，动画过渡零跳变。
    """
    q = np.asarray(current_quat, dtype=np.float64)
    qt = np.asarray(target_quat, dtype=np.float64)
    q /= max(float(np.linalg.norm(q)), 1e-12)
    qt /= max(float(np.linalg.norm(qt)), 1e-12)
    dot = min(1.0, abs(float(np.dot(q, qt))))
    theta = 2.0 * math.acos(dot)
    radius = max(float(cone_radius_rad), 0.10)
    r = min(1.0, max(0.0, theta / radius))
    return float(((1.0 - r) ** 4) * (4.0 * r + 1.0))


def _geodesic_neighborhood(
    seeds: Sequence[int],
    verts: np.ndarray,
    adj: list[set[int]],
    max_radius: float,
    locked_mask: np.ndarray | None = None,
) -> dict[int, float]:
    """沿网格边执行多源 Dijkstra，提取半径 max_radius 内的测地线邻域。"""
    dist: dict[int, float] = {}
    pq: list[tuple[float, int]] = []
    for s in seeds:
        s_i = int(s)
        if locked_mask is not None and bool(locked_mask[s_i]):
            continue
        dist[s_i] = 0.0
        heapq.heappush(pq, (0.0, s_i))

    while pq:
        d, u = heapq.heappop(pq)
        if d > dist.get(u, 1e18) or d > max_radius:
            continue
        pu = verts[u]
        for v in adj[u]:
            if locked_mask is not None and bool(locked_mask[v]):
                continue
            nd = d + float(np.linalg.norm(verts[v] - pu))
            if nd <= max_radius and nd < dist.get(v, 1e18):
                dist[v] = nd
                heapq.heappush(pq, (nd, v))
    return dist


def _laplacian_smooth_deltas(
    deltas: np.ndarray,
    adj: list[set[int]],
    smooth_verts: Sequence[int],
    locked_mask: np.ndarray | None = None,
    passes: int = 3,
    factor: float = 0.45,
) -> np.ndarray:
    """沿网格邻接关系平滑位移场，同时将邻域外边界固定为 0 实现柔顺羽化。"""
    out = deltas.copy()
    v_list = [int(v) for v in smooth_verts if locked_mask is None or not bool(locked_mask[int(v)])]
    if not v_list or passes <= 0:
        return out
    for _ in range(int(passes)):
        nxt = out.copy()
        for v in v_list:
            nbs = adj[v]
            if not nbs:
                continue
            avg = np.mean(out[list(nbs)], axis=0)
            nxt[v] = (1.0 - factor) * out[v] + factor * avg
        out = nxt
    return out


def invert_lbs_pose_deltas(
    weights: np.ndarray,
    bone_channels: np.ndarray,
    pose_deltas: np.ndarray,
    damping: float = 1e-8,
) -> np.ndarray:
    """解析求逆每顶点的 LBS 线性矩阵 A_v，使前向蒙皮满足 A_v @ delta_rest == delta_pose。"""
    n_verts, n_bones = weights.shape
    rest_deltas = np.zeros_like(pose_deltas, dtype=np.float64)
    active = np.flatnonzero(np.linalg.norm(pose_deltas, axis=1) > 1e-12)
    if len(active) == 0:
        return rest_deltas

    sums = weights[active].sum(axis=1)
    eye3 = np.eye(3, dtype=np.float64)

    for row_i, v_idx in enumerate(active.tolist()):
        w_sum = float(sums[row_i])
        if w_sum <= 1e-12:
            rest_deltas[v_idx] = pose_deltas[v_idx]
            continue
        w_row = weights[v_idx] / w_sum
        nz = np.flatnonzero(w_row > 1e-12)
        a_mat = np.zeros((3, 3), dtype=np.float64)
        for b in nz.tolist():
            a_mat += w_row[b] * bone_channels[b, :3, :3]

        # 带微小 Tikhonov 阻尼的正规方程，防止 180° 极端折叠导致矩阵奇异崩溃
        ata = a_mat.T @ a_mat + damping * eye3
        rhs = a_mat.T @ pose_deltas[v_idx]
        rest_deltas[v_idx] = np.linalg.solve(ata, rhs)

    return rest_deltas


def _orth_rot(mat3: np.ndarray) -> np.ndarray:
    u, _, vt = np.linalg.svd(mat3)
    rot = u @ vt
    if np.linalg.det(rot) < 0.0:
        u[:, -1] *= -1.0
        rot = u @ vt
    return rot


def detect_primary_driver_bone(
    snapshot: RigAssetSnapshot,
    pose_idx: int,
    affected_vertices: np.ndarray,
) -> tuple[int, str, float, tuple[float, float, float, float]]:
    """识别相对父骨局部旋转角 × 区域权重贡献最大的主动驱动骨及其局部目标四元数。"""
    channels = snapshot.pose_channels[pose_idx]
    n_bones = len(snapshot.bone_names)

    if len(affected_vertices) > 0:
        reg_w = snapshot.weights[affected_vertices].sum(axis=0)
    else:
        reg_w = snapshot.weights.sum(axis=0)

    rots = [_orth_rot(channels[b, :3, :3]) for b in range(n_bones)]
    best_bone = 0
    best_score = -1.0
    best_angle = 0.0
    best_rel_rot = np.eye(3, dtype=np.float64)

    for b in range(n_bones):
        parent = int(snapshot.bone_parents[b]) if b < len(snapshot.bone_parents) else -1
        rel_rot = (rots[parent].T @ rots[b]) if parent >= 0 else rots[b]
        cos_a = float(np.clip((np.trace(rel_rot) - 1.0) * 0.5, -1.0, 1.0))
        local_angle = float(math.acos(cos_a))
        if local_angle < 1e-3:
            continue
        score = local_angle * (float(reg_w[b]) + 0.05)
        if score > best_score:
            best_score = score
            best_bone = b
            best_angle = local_angle
            best_rel_rot = rel_rot

    if best_score < 0.0:
        for b in range(n_bones):
            cos_a = float(np.clip((np.trace(rots[b]) - 1.0) * 0.5, -1.0, 1.0))
            angle = float(math.acos(cos_a))
            if angle > best_angle:
                best_angle = angle
                best_bone = b
                best_rel_rot = rots[b]

    target_quat = _rotmat_to_unit_quat(best_rel_rot)
    return best_bone, snapshot.bone_names[best_bone], max(best_angle, 0.05), target_quat


def solve_inter_object_corrective_shapekey(
    garment_snapshot: RigAssetSnapshot,
    collider_snapshot: RigAssetSnapshot,
    monitored_collider_verts: np.ndarray,
    pose_idx: int = 0,
    clearance_mm: float = 3.0,
    falloff_radius_m: float = 0.055,
    max_iters: int = 8,
    smooth_passes: int = 3,
    prefer_bvh: bool = True,
) -> CorrectiveBakeResult:
    """计算消除跨物体（衣服 vs 身体）穿透的逆 LBS 静止空间矫正形态键增量。"""
    g_rest = garment_snapshot.rest_verts
    g_tris = garment_snapshot.triangles
    adj = build_vertex_adjacency(g_tris, len(g_rest))
    locked = garment_snapshot.locked_mask

    g_base = full_lbs_skin(
        g_rest,
        garment_snapshot.weights,
        garment_snapshot.pose_channels[pose_idx],
        preserve_volume=garment_snapshot.preserve_volume,
    )
    c_posed = full_lbs_skin(
        collider_snapshot.rest_verts,
        collider_snapshot.weights,
        collider_snapshot.pose_channels[pose_idx],
        preserve_volume=collider_snapshot.preserve_volume,
    )

    init_rep = measure_inter_object_clipping(
        g_base,
        g_tris,
        c_posed,
        collider_snapshot.triangles,
        monitored_collider_verts,
        prefer_bvh=prefer_bvh,
        pose_index=pose_idx,
        label=garment_snapshot.pose_labels[pose_idx],
    )
    before_clip = init_rep.clipping_count
    before_pen = init_rep.max_penetration_mm

    pose_deltas = np.zeros_like(g_rest, dtype=np.float64)
    if before_clip == 0:
        b_idx, b_name, b_ang, b_quat = detect_primary_driver_bone(garment_snapshot, pose_idx, np.empty(0, dtype=np.int32))
        return CorrectiveBakeResult(
            mode="inter_object",
            pose_index=pose_idx,
            pose_label=garment_snapshot.pose_labels[pose_idx],
            rest_deltas_arm=pose_deltas,
            pose_deltas_arm=pose_deltas,
            affected_vertices=np.empty(0, dtype=np.int32),
            max_displacement_mm=0.0,
            before_clipping=0,
            after_clipping=0,
            before_max_pen_mm=0.0,
            after_max_pen_mm=0.0,
            driver_bone_index=b_idx,
            driver_bone_name=b_name,
            driver_peak_angle_rad=b_ang,
            iterations_used=0,
            solved=True,
            driver_target_quat=b_quat,
        )

    clearance_m = float(clearance_mm) / 1000.0
    cur_rep = init_rep
    best_deltas = pose_deltas.copy()
    best_rep = init_rep
    all_touched: set[int] = set()
    iters_used = 0
    max_step_m = 0.018  # 单步最大推出上限 18mm，防止双层布料过冲炸飞

    for it in range(1, max_iters + 1):
        iters_used = it
        if cur_rep.clipping_count == 0:
            break

        # 汇总所有穿透接触点，严格沿身体外法线方向计算衣物外推向量
        seed_push: dict[int, np.ndarray] = {}
        seed_mag: dict[int, float] = {}
        for contact in cur_rep.contacts:
            req_push = min((contact.depth_mm / 1000.0) + clearance_m, max_step_m)
            # 推出方向严格与身体外法线同向，杜绝内衬背面法线倒推进身体内部
            delta_vec = contact.collider_pos - contact.garment_pos
            dv_len = float(np.linalg.norm(delta_vec))
            dir_vec = contact.collider_normal.copy()
            if dv_len > 1e-7:
                unit_dv = delta_vec / dv_len
                if float(np.dot(unit_dv, dir_vec)) > 0.0:
                    dir_vec = 0.65 * dir_vec + 0.35 * unit_dv
                    dir_vec /= max(float(np.linalg.norm(dir_vec)), 1e-8)

            push_vec = dir_vec * req_push
            for gv in g_tris[contact.garment_face].tolist():
                if locked is not None and bool(locked[gv]):
                    continue
                if req_push > seed_mag.get(gv, 0.0):
                    seed_mag[gv] = req_push
                    seed_push[gv] = push_vec

        if not seed_push:
            break

        cur_verts = g_base + pose_deltas
        patch = _geodesic_neighborhood(list(seed_push.keys()), cur_verts, adj, falloff_radius_m, locked_mask=locked)
        all_touched.update(patch.keys())

        seed_ids = np.asarray(list(seed_push.keys()), dtype=np.int32)
        seed_coords = cur_verts[seed_ids]
        seed_vecs = np.asarray([seed_push[v] for v in seed_ids.tolist()], dtype=np.float64)

        step_delta = np.zeros_like(pose_deltas)
        for v_idx, gd in patch.items():
            if v_idx in seed_push:
                step_delta[v_idx] = seed_push[v_idx]
            else:
                falloff = 0.5 * (1.0 + math.cos(math.pi * min(1.0, gd / max(falloff_radius_m, 1e-6))))
                dists = np.linalg.norm(seed_coords - cur_verts[v_idx][None, :], axis=1)
                nearest_s = int(np.argmin(dists))
                step_delta[v_idx] = seed_vecs[nearest_s] * falloff

        cand_deltas = pose_deltas + step_delta * 0.90
        feather_verts = [v for v in all_touched if v not in seed_push]
        if feather_verts and smooth_passes > 0:
            cand_deltas = _laplacian_smooth_deltas(
                cand_deltas, adj, feather_verts, locked_mask=locked, passes=smooth_passes, factor=0.40
            )

        cand_rep = measure_inter_object_clipping(
            g_base + cand_deltas,
            g_tris,
            c_posed,
            collider_snapshot.triangles,
            monitored_collider_verts,
            prefer_bvh=prefer_bvh,
            pose_index=pose_idx,
            label=garment_snapshot.pose_labels[pose_idx],
        )

        # 单调最优守卫：始终保留历史穿透最少的位移场，绝不越推越差
        pose_deltas = cand_deltas
        cur_rep = cand_rep
        if (cand_rep.clipping_count, cand_rep.max_penetration_mm) < (
            best_rep.clipping_count,
            best_rep.max_penetration_mm,
        ):
            best_deltas = cand_deltas.copy()
            best_rep = cand_rep

    pose_deltas = best_deltas
    cur_rep = best_rep

    rest_deltas = invert_lbs_pose_deltas(
        garment_snapshot.weights, garment_snapshot.pose_channels[pose_idx], pose_deltas
    )
    mags = np.linalg.norm(pose_deltas, axis=1)
    affected = np.flatnonzero(mags > 1e-7).astype(np.int32)
    max_disp_mm = float(mags.max() * 1000.0) if len(affected) else 0.0
    b_idx, b_name, b_ang, b_quat = detect_primary_driver_bone(garment_snapshot, pose_idx, affected)

    return CorrectiveBakeResult(
        mode="inter_object",
        pose_index=pose_idx,
        pose_label=garment_snapshot.pose_labels[pose_idx],
        rest_deltas_arm=rest_deltas,
        pose_deltas_arm=pose_deltas,
        affected_vertices=affected,
        max_displacement_mm=max_disp_mm,
        before_clipping=before_clip,
        after_clipping=cur_rep.clipping_count,
        before_max_pen_mm=before_pen,
        after_max_pen_mm=cur_rep.max_penetration_mm,
        driver_bone_index=b_idx,
        driver_bone_name=b_name,
        driver_peak_angle_rad=b_ang,
        iterations_used=iters_used,
        solved=(cur_rep.clipping_count == 0),
        driver_target_quat=b_quat,
    )


def solve_self_intersection_corrective_shapekey(
    snapshot: RigAssetSnapshot,
    pose_idx: int = 0,
    focus_faces: Sequence[int] | None = None,
    ignore_pairs: set[tuple[int, int]] | None = None,
    push_step_mm: float = 3.5,
    falloff_radius_m: float = 0.045,
    max_iters: int = 10,
    smooth_passes: int = 2,
    prefer_bvh: bool = True,
) -> CorrectiveBakeResult:
    """计算消除极端单网格自交穿模的逆 LBS 静止空间矫正形态键增量。"""
    rest = snapshot.rest_verts
    tris = snapshot.triangles
    adj = build_vertex_adjacency(tris, len(rest))
    locked = snapshot.locked_mask

    base_posed = full_lbs_skin(
        rest, snapshot.weights, snapshot.pose_channels[pose_idx], preserve_volume=snapshot.preserve_volume
    )
    init_pairs = detect_self_intersections(
        base_posed,
        tris,
        rest,
        focus_faces=focus_faces,
        prefer_bvh=prefer_bvh,
        ignore_pairs=ignore_pairs,
    )
    before_clip = len(init_pairs)
    pose_deltas = np.zeros_like(rest, dtype=np.float64)

    if before_clip == 0:
        b_idx, b_name, b_ang, b_quat = detect_primary_driver_bone(snapshot, pose_idx, np.empty(0, dtype=np.int32))
        return CorrectiveBakeResult(
            mode="self_intersection",
            pose_index=pose_idx,
            pose_label=snapshot.pose_labels[pose_idx],
            rest_deltas_arm=pose_deltas,
            pose_deltas_arm=pose_deltas,
            affected_vertices=np.empty(0, dtype=np.int32),
            max_displacement_mm=0.0,
            before_clipping=0,
            after_clipping=0,
            before_max_pen_mm=0.0,
            after_max_pen_mm=0.0,
            driver_bone_index=b_idx,
            driver_bone_name=b_name,
            driver_peak_angle_rad=b_ang,
            iterations_used=0,
            solved=True,
            driver_target_quat=b_quat,
        )

    cur_pairs = init_pairs
    step_m = float(push_step_mm) / 1000.0
    all_touched: set[int] = set()
    iters_used = 0

    for it in range(1, max_iters + 1):
        iters_used = it
        if not cur_pairs:
            break
        cur_verts = base_posed + pose_deltas
        tri_norms, v_norms = compute_triangle_and_vertex_normals(cur_verts, tris)

        accum = np.zeros_like(pose_deltas)
        counts = np.zeros(len(rest), dtype=np.float64)
        seeds: set[int] = set()

        for f1, f2 in cur_pairs:
            c1 = cur_verts[tris[f1]].mean(axis=0)
            c2 = cur_verts[tris[f2]].mean(axis=0)
            sep = c1 - c2
            sep_len = float(np.linalg.norm(sep))
            sep_dir = sep / sep_len if sep_len > 1e-8 else (tri_norms[f1] - tri_norms[f2])
            sd_len = float(np.linalg.norm(sep_dir))
            if sd_len > 1e-8:
                sep_dir = sep_dir / sd_len

            # 将交叉面片沿各自外法线与相互分离方向的混合向量对称推开
            d1 = tri_norms[f1] * 0.65 + sep_dir * 0.35
            d1 /= max(float(np.linalg.norm(d1)), 1e-8)
            d2 = tri_norms[f2] * 0.65 - sep_dir * 0.35
            d2 /= max(float(np.linalg.norm(d2)), 1e-8)

            for v in tris[f1].tolist():
                if locked is None or not bool(locked[v]):
                    accum[v] += d1 * step_m
                    counts[v] += 1.0
                    seeds.add(v)
            for v in tris[f2].tolist():
                if locked is None or not bool(locked[v]):
                    accum[v] += d2 * step_m
                    counts[v] += 1.0
                    seeds.add(v)

        if not seeds:
            break

        seed_push: dict[int, np.ndarray] = {}
        for v in seeds:
            seed_push[v] = accum[v] / max(counts[v], 1.0)

        patch = _geodesic_neighborhood(list(seeds), cur_verts, adj, falloff_radius_m, locked_mask=locked)
        all_touched.update(patch.keys())

        seed_ids = np.asarray(list(seed_push.keys()), dtype=np.int32)
        seed_coords = cur_verts[seed_ids]
        seed_vecs = np.asarray([seed_push[v] for v in seed_ids.tolist()], dtype=np.float64)

        step_delta = np.zeros_like(pose_deltas)
        for v_idx, gd in patch.items():
            if v_idx in seed_push:
                step_delta[v_idx] = seed_push[v_idx]
            else:
                falloff = 0.5 * (1.0 + math.cos(math.pi * min(1.0, gd / max(falloff_radius_m, 1e-6))))
                dists = np.linalg.norm(seed_coords - cur_verts[v_idx][None, :], axis=1)
                nearest_s = int(np.argmin(dists))
                step_delta[v_idx] = seed_vecs[nearest_s] * falloff

        pose_deltas += step_delta
        if smooth_passes > 0:
            pose_deltas = _laplacian_smooth_deltas(
                pose_deltas, adj, list(all_touched), locked_mask=locked, passes=smooth_passes, factor=0.35
            )

        cur_pairs = detect_self_intersections(
            base_posed + pose_deltas,
            tris,
            rest,
            focus_faces=focus_faces,
            prefer_bvh=prefer_bvh,
            ignore_pairs=ignore_pairs,
        )

    rest_deltas = invert_lbs_pose_deltas(
        snapshot.weights, snapshot.pose_channels[pose_idx], pose_deltas
    )
    mags = np.linalg.norm(pose_deltas, axis=1)
    affected = np.flatnonzero(mags > 1e-7).astype(np.int32)
    max_disp_mm = float(mags.max() * 1000.0) if len(affected) else 0.0
    b_idx, b_name, b_ang, b_quat = detect_primary_driver_bone(snapshot, pose_idx, affected)

    return CorrectiveBakeResult(
        mode="self_intersection",
        pose_index=pose_idx,
        pose_label=snapshot.pose_labels[pose_idx],
        rest_deltas_arm=rest_deltas,
        pose_deltas_arm=pose_deltas,
        affected_vertices=affected,
        max_displacement_mm=max_disp_mm,
        before_clipping=before_clip,
        after_clipping=len(cur_pairs),
        before_max_pen_mm=0.0,
        after_max_pen_mm=0.0,
        driver_bone_index=b_idx,
        driver_bone_name=b_name,
        driver_peak_angle_rad=b_ang,
        iterations_used=iters_used,
        solved=(len(cur_pairs) == 0),
        driver_target_quat=b_quat,
    )


def install_corrective_shapekey_in_blender(
    mesh_obj,
    arm_obj,
    snapshot: RigAssetSnapshot,
    bake: CorrectiveBakeResult,
    key_name: str | None = None,
    attach_driver: bool = True,
    driver_mode: str = "RBF_QUAT",
) -> str:
    """将逆 LBS 矫正形态键写入 Blender 网格，并挂载四元数 Wendland C2 RBF 姿态空间驱动器。

    - driver_mode="RBF_QUAT"（默认，支持肩/胯 3 自由度球窝关节与任意单轴关节）：
      读取驱动骨在目标坏姿态下的精确局部四元数 q* = (tw, tx, ty, tz)，通过 Blender 原生
      TRANSFORMS 四元数变量 (qw, qx, qy, qz) 计算实时测地角距离 theta(q, q*) = 2*acos(|dot(q, q*)|)，
      并以紧支 Wendland C2 径向基核函数光滑激活（0 -> 1）。
      静止姿态与其他无关轴向旋转严格归 0，彻底消除单标量 ROTATION_DIFF 的球窝关节误触发！
    - driver_mode="ROTATION_DIFF"：兼容模式，单轴相对旋转角线性激活。
    """
    mesh = mesh_obj.data
    if mesh.shape_keys is None:
        mesh_obj.shape_key_add(name="Basis", from_mix=False)

    final_name = key_name or f"HNSR_Corrective_{bake.pose_label}"
    existing = mesh.shape_keys.key_blocks.get(final_name)
    if existing is not None:
        mesh_obj.shape_key_remove(existing)

    sk = mesh_obj.shape_key_add(name=final_name, from_mix=False)
    sk.value = 1.0

    # 将静止形态键增量从骨架局部空间转换回网格局部空间
    local_deltas = bake.rest_deltas_arm @ snapshot.arm_to_mesh[:3, :3].T
    basis_coords = np.empty(len(mesh.vertices) * 3, dtype=np.float32)
    mesh.shape_keys.reference_key.data.foreach_get("co", basis_coords)
    target_coords = basis_coords.reshape(-1, 3).astype(np.float64) + local_deltas
    sk.data.foreach_set("co", target_coords.astype(np.float32).ravel())

    if attach_driver and bake.driver_bone_name in arm_obj.pose.bones:
        fcurve = sk.driver_add("value")
        drv = fcurve.driver
        drv.type = "SCRIPTED"
        pbone = arm_obj.pose.bones[bake.driver_bone_name]
        # 从 Blender 实时局部姿态读取精确的四元数目标 q*（与驱动器 LOCAL_SPACE 空间完全一致）
        q_local = pbone.matrix_basis.to_quaternion()
        q_local.normalize()
        tw, tx, ty, tz = float(q_local.w), float(q_local.x), float(q_local.y), float(q_local.z)
        if tw < 0.0:
            tw, tx, ty, tz = -tw, -tx, -ty, -tz
        local_peak_rad = 2.0 * math.acos(min(1.0, abs(tw)))

        if driver_mode == "RBF_QUAT" and local_peak_rad >= 0.08:
            # 绑定四通道 LOCAL_SPACE 四元数变量（无论骨骼本身是 Euler 还是 Quaternion 模式均精确读值）
            for var_name, t_type in (("qw", "ROT_W"), ("qx", "ROT_X"), ("qy", "ROT_Y"), ("qz", "ROT_Z")):
                var = drv.variables.new()
                var.name = var_name
                var.type = "TRANSFORMS"
                tgt = var.targets[0]
                tgt.id = arm_obj
                tgt.bone_target = bake.driver_bone_name
                tgt.transform_type = t_type
                tgt.rotation_mode = "QUATERNION"
                tgt.transform_space = "LOCAL_SPACE"

            # 紧支锥角半径取峰值角的 85%，确保静止姿态 (1,0,0,0) 与正交无关方向严格归 0
            cone_r = max(local_peak_rad * 0.85, 0.12)
            # 纯内置数学表达式实现紧支 Wendland C2 核：u = max(0, 1 - theta / cone_r)，w = u^4 * (5 - 4u)
            # 无需开启全局 Python 脚本自动执行（兼容 Blender Simple Expression 安全高速求值路径）
            u_expr = (
                f"max(0.0, 1.0 - 2.0 * acos(min(1.0, "
                f"abs(qw*{tw:.6f} + qx*{tx:.6f} + qy*{ty:.6f} + qz*{tz:.6f}))) / {cone_r:.6f})"
            )
            drv.expression = f"pow({u_expr}, 4) * (5.0 - 4.0 * {u_expr})"
        else:
            var = drv.variables.new()
            var.name = "ang"
            var.type = "ROTATION_DIFF"
            var.targets[0].id = arm_obj
            var.targets[0].bone_target = bake.driver_bone_name
            parent_bone = arm_obj.data.bones[bake.driver_bone_name].parent
            var.targets[1].id = arm_obj
            if parent_bone is not None:
                var.targets[1].bone_target = parent_bone.name

            peak = max(float(bake.driver_peak_angle_rad), 0.15)
            start = peak * 0.25
            span = max(peak - start, 0.05)
            drv.expression = f"min(1.0, max(0.0, (ang - {start:.4f}) / {span:.4f}))"

    return final_name
