"""拼图 2：局部 K 骨单纯形权重重分配、增量 LBS 极速蒙皮与 SVD 形变质量守卫。

将原本的双骨标量份额推广到任意 K 根活跃骨的交界区域（肘 K=2、肩/胯 K=3..4+），
严格保持非活跃骨骼权重不变、每顶点总权重和守恒。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

import numpy as np


def project_to_simplex_1d(vec: np.ndarray) -> np.ndarray:
    """将 1D 向量欧氏投影到概率单纯形 {x >= 0, sum(x) = 1} 上。"""
    v = np.asarray(vec, dtype=np.float64)
    n = len(v)
    if n == 0:
        return v.copy()
    u = np.sort(v)[::-1]
    cssv = np.cumsum(u) - 1.0
    ind = np.arange(1, n + 1, dtype=np.float64)
    cond = u - cssv / ind > 0
    if not np.any(cond):
        return np.full(n, 1.0 / n, dtype=np.float64)
    rho = int(np.flatnonzero(cond)[-1])
    theta = cssv[rho] / float(rho + 1)
    proj = np.maximum(v - theta, 0.0)
    total = proj.sum()
    return proj / total if total > 1e-15 else np.full(n, 1.0 / n, dtype=np.float64)


def project_rows_to_simplex(matrix: np.ndarray) -> np.ndarray:
    """将 (R, K) 矩阵的每一行向量化投影到概率单纯形上。"""
    arr = np.asarray(matrix, dtype=np.float64)
    if arr.ndim != 2:
        raise ValueError(f"Expected 2D array (R, K), got shape {arr.shape}")
    n_rows, k = arr.shape
    if n_rows == 0:
        return arr.copy()
    if k == 1:
        return np.ones((n_rows, 1), dtype=np.float64)

    u = np.sort(arr, axis=1)[:, ::-1]
    cssv = np.cumsum(u, axis=1) - 1.0
    ind = np.arange(1, k + 1, dtype=np.float64)[None, :]
    cond = (u - cssv / ind) > 0.0
    # 查找每行满足投影条件的最大索引 rho
    rho = np.sum(cond, axis=1) - 1
    valid = rho >= 0
    rho_safe = np.maximum(rho, 0)
    theta = cssv[np.arange(n_rows), rho_safe] / (rho_safe + 1.0)
    proj = np.maximum(arr - theta[:, None], 0.0)
    totals = proj.sum(axis=1, keepdims=True)
    fallback = np.full((n_rows, k), 1.0 / k, dtype=np.float64)
    good = valid & (totals[:, 0] > 1e-15)
    out = np.where(good[:, None], proj / np.maximum(totals, 1e-15), fallback)
    return out


def extract_simplex_shares(
    weights: np.ndarray,
    region: np.ndarray,
    active_bones: Sequence[int],
    min_active_sum: float = 1e-10,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """提取可编辑区内各顶点的活跃骨权重总和、单纯形份额与活跃掩码。"""
    region_idx = np.asarray(region, dtype=np.int32)
    bone_idx = np.asarray(active_bones, dtype=np.int32)
    if len(bone_idx) < 2:
        raise ValueError("Simplex redistribution requires at least 2 active bones (K >= 2).")
    sub = np.asarray(weights[np.ix_(region_idx, bone_idx)], dtype=np.float64)
    active_totals = sub.sum(axis=1)
    active_mask = active_totals > min_active_sum
    k = len(bone_idx)
    shares = np.zeros((len(region_idx), k), dtype=np.float64)
    if np.any(active_mask):
        shares[active_mask] = sub[active_mask] / active_totals[active_mask, None]
    return active_totals, shares, active_mask


def apply_simplex_redistribution(
    weights: np.ndarray,
    region: np.ndarray,
    active_bones: Sequence[int],
    shares: np.ndarray,
    min_active_sum: float = 1e-10,
) -> np.ndarray:
    """在可编辑区内应用 K 骨单纯形份额重分配，同时严格锁死所有非活跃骨与区外顶点。"""
    region_idx = np.asarray(region, dtype=np.int32)
    bone_idx = np.asarray(active_bones, dtype=np.int32)
    if len(region_idx) == 0:
        return weights.copy()

    changed = np.asarray(weights, dtype=np.float64).copy()
    sub = changed[np.ix_(region_idx, bone_idx)]
    active_totals = sub.sum(axis=1)
    active_mask = active_totals > min_active_sum
    if not np.any(active_mask):
        return changed

    proj_shares = project_rows_to_simplex(np.asarray(shares, dtype=np.float64))
    if proj_shares.shape != (len(region_idx), len(bone_idx)):
        raise ValueError(
            f"Expected shares shape {(len(region_idx), len(bone_idx))}, got {proj_shares.shape}"
        )

    new_sub = sub.copy()
    new_sub[active_mask] = active_totals[active_mask, None] * proj_shares[active_mask]
    changed[np.ix_(region_idx, bone_idx)] = new_sub
    return changed


def infer_active_bones_for_region(
    weights: np.ndarray,
    region: np.ndarray,
    max_bones: int = 4,
    min_region_share: float = 0.015,
    bone_parents: Sequence[int] | None = None,
) -> tuple[int, ...]:
    """自动推断可编辑区内贡献最大的前 K 根活跃变形骨骼。"""
    region_idx = np.asarray(region, dtype=np.int32)
    if len(region_idx) == 0:
        raise ValueError("Cannot infer active bones for an empty region.")
    max_bones = max(2, int(max_bones))

    totals = weights[region_idx].sum(axis=0)
    grand = float(totals.sum())
    if grand <= 1e-12:
        raise ValueError("Selected region has zero deform weights.")

    order = np.argsort(-totals)
    chosen: list[int] = []
    for col in order.tolist():
        if totals[col] <= 1e-10:
            break
        ratio = float(totals[col]) / grand
        if len(chosen) < 2 or (len(chosen) < max_bones and ratio >= min_region_share):
            chosen.append(int(col))
        if len(chosen) >= max_bones:
            break

    # 回退处理：若区域目前仅受 1 根骨影响，则自动配对其父骨或首个子骨
    if len(chosen) == 1 and bone_parents is not None:
        only = chosen[0]
        parent = int(bone_parents[only])
        if parent >= 0 and parent != only:
            chosen.append(parent)
        else:
            for idx, p in enumerate(bone_parents):
                if int(p) == only and idx != only:
                    chosen.append(int(idx))
                    break

    if len(chosen) < 2:
        raise ValueError("Could not identify at least 2 active bones for simplex redistribution.")
    return tuple(chosen)


def mat4_to_unit_dual_quaternion(mat4: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """将 4x4 刚体变换矩阵转换为单位对偶四元数 (q_r, q_d)，严格符合 Kavan et al. (2007)。

    其中：
      q_r = (w, x, y, z) 为单位旋转四元数（通过 SVD 极分解剔除微小缩放漂移）；
      q_d = 0.5 * (0, t_x, t_y, t_z) * q_r 为对偶平移四元数。
    """
    m = np.asarray(mat4, dtype=np.float64)
    u, _, vt = np.linalg.svd(m[:3, :3])
    rot = u @ vt
    if np.linalg.det(rot) < 0.0:
        u[:, -1] *= -1.0
        rot = u @ vt

    # Shepperd 数值稳健旋转矩阵 -> 单位四元数 (w, x, y, z)
    tr = float(rot[0, 0] + rot[1, 1] + rot[2, 2])
    if tr > 0.0:
        s = 2.0 * float(np.sqrt(max(tr + 1.0, 1e-15)))
        w = 0.25 * s
        x = (rot[2, 1] - rot[1, 2]) / s
        y = (rot[0, 2] - rot[2, 0]) / s
        z = (rot[1, 0] - rot[0, 1]) / s
    elif rot[0, 0] > rot[1, 1] and rot[0, 0] > rot[2, 2]:
        s = 2.0 * float(np.sqrt(max(1.0 + rot[0, 0] - rot[1, 1] - rot[2, 2], 1e-15)))
        w = (rot[2, 1] - rot[1, 2]) / s
        x = 0.25 * s
        y = (rot[0, 1] + rot[1, 0]) / s
        z = (rot[0, 2] + rot[2, 0]) / s
    elif rot[1, 1] > rot[2, 2]:
        s = 2.0 * float(np.sqrt(max(1.0 + rot[1, 1] - rot[0, 0] - rot[2, 2], 1e-15)))
        w = (rot[0, 2] - rot[2, 0]) / s
        x = (rot[0, 1] + rot[1, 0]) / s
        y = 0.25 * s
        z = (rot[1, 2] + rot[2, 1]) / s
    else:
        s = 2.0 * float(np.sqrt(max(1.0 + rot[2, 2] - rot[0, 0] - rot[1, 1], 1e-15)))
        w = (rot[1, 0] - rot[0, 1]) / s
        x = (rot[0, 2] + rot[2, 0]) / s
        y = (rot[1, 2] + rot[2, 1]) / s
        z = 0.25 * s

    qr = np.array([w, x, y, z], dtype=np.float64)
    qr /= max(float(np.linalg.norm(qr)), 1e-15)

    tx, ty, tz = float(m[0, 3]), float(m[1, 3]), float(m[2, 3])
    # q_d = 0.5 * (0, tx, ty, tz) * (w, x, y, z)
    qd = 0.5 * np.array([
        -tx * qr[1] - ty * qr[2] - tz * qr[3],
        tx * qr[0] + ty * qr[3] - tz * qr[2],
        -tx * qr[3] + ty * qr[0] + tz * qr[1],
        tx * qr[2] - ty * qr[1] + tz * qr[0],
    ], dtype=np.float64)
    return qr, qd


def full_dqs_skin(
    rest_verts: np.ndarray,
    weights: np.ndarray,
    bone_channels: np.ndarray,
) -> np.ndarray:
    """精确双四元数保体积蒙皮（Dual Quaternion Skinning, Kavan et al. 2007）。

    完全匹配 Blender Armature 修改器开启 `use_deform_preserve_volume = True` 时的变形行为：
    1. 将每根变形骨的 4x4 矩阵转换为单位对偶四元数 (q_r, q_d)；
    2. 对每个顶点以最大权重主骨作为参考半球，执行最短路径反极性符号对齐
       （若 dot(q_ref, q_b) < 0 则翻转 (q_r, q_d) 符号），避免 180° 扭转塌陷；
    3. 对混合后的对偶四元数执行模长归一化，并精确还原 3D 顶点位置。
    """
    n_verts = len(rest_verts)
    n_bones = weights.shape[1]
    sums = weights.sum(axis=1)
    result = rest_verts.copy()
    active_verts = sums > 1e-12
    if not np.any(active_verts):
        return result

    # 预计算每根骨的单位对偶四元数 (B, 4)
    bone_qr = np.empty((n_bones, 4), dtype=np.float64)
    bone_qd = np.empty((n_bones, 4), dtype=np.float64)
    for b in range(n_bones):
        bone_qr[b], bone_qd[b] = mat4_to_unit_dual_quaternion(bone_channels[b])

    # 以每行最大权重骨骼作为参考半球基准
    act_idx = np.flatnonzero(active_verts)
    w_act = weights[act_idx]
    ref_bone = np.argmax(w_act, axis=1)
    ref_qr = bone_qr[ref_bone]  # (Va, 4)

    blend_qr = np.zeros((len(act_idx), 4), dtype=np.float64)
    blend_qd = np.zeros((len(act_idx), 4), dtype=np.float64)

    for b in range(n_bones):
        col = w_act[:, b]
        nz = np.flatnonzero(col > 1e-12)
        if len(nz) == 0:
            continue
        dots = ref_qr[nz] @ bone_qr[b]
        signs = np.where(dots < 0.0, -1.0, 1.0)
        eff = (col[nz] * signs)[:, None]
        blend_qr[nz] += eff * bone_qr[b][None, :]
        blend_qd[nz] += eff * bone_qd[b][None, :]

    # 严格对偶归一化：q_r' = q_r / ||q_r||，q_d' = q_d / ||q_r||
    norm_r = np.maximum(np.linalg.norm(blend_qr, axis=1, keepdims=True), 1e-15)
    qr = blend_qr / norm_r
    qd = blend_qd / norm_r
    # 消除非零点积残留确保严格单位对偶四元数（dot(qr, qd) == 0）
    qd = qd - np.sum(qr * qd, axis=1, keepdims=True) * qr

    # 还原平移向量 t = 2 * (q_d * conj(q_r)).vec
    r0 = qr[:, 0:1]
    rv = qr[:, 1:4]
    d0 = qd[:, 0:1]
    dv = qd[:, 1:4]
    trans = 2.0 * (r0 * dv - d0 * rv + np.cross(rv, dv))

    # 四元数旋转静止顶点：v' = v + 2 * cross(rv, cross(rv, v) + r0 * v) + trans
    v0 = rest_verts[act_idx]
    c1 = np.cross(rv, v0) + r0 * v0
    v_rot = v0 + 2.0 * np.cross(rv, c1)
    result[act_idx] = v_rot + trans
    return result


def full_lbs_skin(
    rest_verts: np.ndarray,
    weights: np.ndarray,
    bone_channels: np.ndarray,
    preserve_volume: bool = False,
) -> np.ndarray:
    """单姿态精确蒙皮（preserve_volume=False 走 LBS，True 自动切换 Kavan 2007 DQS 双四元数）。"""
    if preserve_volume:
        return full_dqs_skin(rest_verts, weights, bone_channels)

    n_verts = len(rest_verts)
    sums = weights.sum(axis=1)
    result = rest_verts.copy()
    active_verts = sums > 1e-12
    if not np.any(active_verts):
        return result

    result[active_verts] = 0.0
    inv_sums = np.zeros(n_verts, dtype=np.float64)
    inv_sums[active_verts] = 1.0 / sums[active_verts]

    # 仅遍历存在非零权重的骨骼（对百骨级稀疏骨架极为高效）
    n_bones = weights.shape[1]
    for b in range(n_bones):
        col = weights[:, b]
        nz = np.flatnonzero(col > 1e-12)
        if len(nz) == 0:
            continue
        mat = bone_channels[b]
        transformed = rest_verts[nz] @ mat[:3, :3].T + mat[:3, 3]
        eff_w = col[nz] * inv_sums[nz]
        result[nz] += eff_w[:, None] * transformed

    return result


@dataclass
class IncrementalLBSContext:
    """预计算的多姿态增量蒙皮上下文（自动适配 LBS 与 Kavan 2007 DQS 双四元数保体积）。"""

    rest_verts: np.ndarray          # (V, 3) 静止顶点坐标
    region: np.ndarray              # (R,) 可编辑区顶点索引
    active_bones: tuple[int, ...]   # 长度为 K 的活跃骨骼索引
    active_totals: np.ndarray       # (R,) 各顶点在活跃骨上的有效权重总和
    original_shares: np.ndarray     # (R, K) 基线单纯形份额
    active_mask: np.ndarray         # (R,) 活跃权重总和 > 0 的可编辑掩码
    baseline_poses: np.ndarray      # (P, V, 3) 各姿态基线变形顶点
    bone_targets: np.ndarray        # (P, K, R, 3) 单根活跃骨变换后的区域顶点目标位置
    preserve_volume: bool = False   # 是否启用双四元数保体积蒙皮（DQS）
    region_base_weights: np.ndarray | None = None  # (R, B) DQS 局部精确重算所需的区域基线权重
    pose_channels: np.ndarray | None = None        # (P, B, 4, 4) DQS 局部精确重算所需的姿态矩阵

    @classmethod
    def build(
        cls,
        rest_verts: np.ndarray,
        weights: np.ndarray,
        pose_channels: np.ndarray,
        region: np.ndarray,
        active_bones: Sequence[int],
        min_active_sum: float = 1e-10,
        preserve_volume: bool = False,
    ) -> "IncrementalLBSContext":
        region_idx = np.asarray(region, dtype=np.int32)
        bone_tuple = tuple(int(b) for b in active_bones)
        active_totals, original_shares, active_mask = extract_simplex_shares(
            weights, region_idx, bone_tuple, min_active_sum=min_active_sum
        )
        n_poses = pose_channels.shape[0]
        n_verts = rest_verts.shape[0]
        k = len(bone_tuple)
        n_reg = len(region_idx)

        baseline_poses = np.empty((n_poses, n_verts, 3), dtype=np.float64)
        bone_targets = np.empty((n_poses, k, n_reg, 3), dtype=np.float64)
        reg_rest = rest_verts[region_idx]

        # 兼容未严格归一化的原始权重行和
        row_sums = weights[region_idx].sum(axis=1)
        norm_factor = np.where(row_sums > 1e-12, 1.0 / np.maximum(row_sums, 1e-12), 1.0)
        eff_active_totals = active_totals * norm_factor

        for p in range(n_poses):
            channels = pose_channels[p]
            baseline_poses[p] = full_lbs_skin(
                rest_verts, weights, channels, preserve_volume=preserve_volume
            )
            for j, b in enumerate(bone_tuple):
                mat = channels[b]
                bone_targets[p, j] = reg_rest @ mat[:3, :3].T + mat[:3, 3]

        return cls(
            rest_verts=rest_verts,
            region=region_idx,
            active_bones=bone_tuple,
            active_totals=eff_active_totals,
            original_shares=original_shares,
            active_mask=active_mask,
            baseline_poses=baseline_poses,
            bone_targets=bone_targets,
            preserve_volume=bool(preserve_volume),
            region_base_weights=weights[region_idx].copy() if preserve_volume else None,
            pose_channels=pose_channels if preserve_volume else None,
        )

    def skin_pose(self, pose_idx: int, candidate_shares: np.ndarray) -> np.ndarray:
        """返回指定姿态下的完整变形顶点坐标 (V, 3)（LBS 走微秒级增量，DQS 走局部精确双四元数）。"""
        verts = self.baseline_poses[pose_idx].copy()
        if len(self.region) == 0 or not np.any(self.active_mask):
            return verts
        if self.preserve_volume and self.region_base_weights is not None and self.pose_channels is not None:
            local_w = self.region_base_weights.copy()
            new_sub = candidate_shares * self.active_totals[:, None]
            for j, b in enumerate(self.active_bones):
                local_w[self.active_mask, b] = new_sub[self.active_mask, j]
            verts[self.region] = full_dqs_skin(
                self.rest_verts[self.region], local_w, self.pose_channels[pose_idx]
            )
            return verts

        delta_w = (candidate_shares - self.original_shares) * self.active_totals[:, None]
        delta_w[~self.active_mask] = 0.0
        # 将 (R, K) 权重差量与 (K, R, 3) 单骨目标坐标收缩为 (R, 3) 增量位移
        delta_pos = np.einsum("rk,krd->rd", delta_w, self.bone_targets[pose_idx])
        verts[self.region] += delta_pos
        return verts

    def weight_delta_l2(self, candidate_shares: np.ndarray) -> float:
        """计算可编辑区活跃骨权重的均方扰动惩罚。"""
        if len(self.region) == 0:
            return 0.0
        delta_w = (candidate_shares - self.original_shares) * self.active_totals[:, None]
        delta_w[~self.active_mask] = 0.0
        return float(np.mean(delta_w * delta_w))


class DeformationMetricContext:
    """预计算的静止微分几何上下文，用于评估 SVD 拉伸、压缩、面积比与二面角折痕。"""

    def __init__(self, rest_verts: np.ndarray, triangles: np.ndarray, focus_faces: np.ndarray):
        focus = np.asarray(focus_faces, dtype=np.int32)
        tris_all = triangles[focus]
        v_tri = rest_verts[tris_all]
        e1 = v_tri[:, 1] - v_tri[:, 0]
        e2 = v_tri[:, 2] - v_tri[:, 0]
        cross = np.cross(e1, e2)
        areas = np.linalg.norm(cross, axis=1)

        # 安全过滤静止零面积退化三角面，防止 Cholesky 分解报错
        valid = areas >= 1e-10
        if not np.any(valid):
            self.focus_faces = np.empty(0, dtype=np.int32)
            self.focus_tris = np.empty((0, 3), dtype=np.int32)
            self.inverse = np.empty((0, 2, 2), dtype=np.float64)
            self.rest_area = np.empty(0, dtype=np.float64)
            self.edge_a = np.empty(0, dtype=np.int32)
            self.edge_b = np.empty(0, dtype=np.int32)
            self.rest_angles = np.empty(0, dtype=np.float64)
            return

        self.focus_faces = focus[valid]
        self.focus_tris = tris_all[valid]
        e1 = e1[valid]
        e2 = e2[valid]
        self.rest_area = areas[valid]
        rest_normals = cross[valid] / self.rest_area[:, None]
        rest_d = np.stack((e1, e2), axis=-1)
        gram = rest_d.transpose(0, 2, 1) @ rest_d
        # 构造局部格拉姆矩阵并做 Cholesky 逆分解
        self.inverse = np.linalg.inv(np.linalg.cholesky(gram).transpose(0, 2, 1))

        edge_map: dict[tuple[int, int], list[int]] = {}
        for local_idx, tri in enumerate(self.focus_tris.tolist()):
            for corner in range(3):
                a, b = tri[corner], tri[(corner + 1) % 3]
                key = (a, b) if a < b else (b, a)
                edge_map.setdefault(key, []).append(local_idx)

        shared_pairs = [vals for vals in edge_map.values() if len(vals) == 2]
        if shared_pairs:
            pair_arr = np.asarray(shared_pairs, dtype=np.int32)
            self.edge_a = pair_arr[:, 0]
            self.edge_b = pair_arr[:, 1]
            dots = np.clip((rest_normals[self.edge_a] * rest_normals[self.edge_b]).sum(axis=1), -1.0, 1.0)
            self.rest_angles = np.degrees(np.arccos(dots))
        else:
            self.edge_a = np.empty(0, dtype=np.int32)
            self.edge_b = np.empty(0, dtype=np.int32)
            self.rest_angles = np.empty(0, dtype=np.float64)

    def evaluate(self, vertices: np.ndarray) -> dict[str, float | int]:
        if len(self.focus_faces) == 0:
            return {
                "min_area": 1.0,
                "min_stretch": 1.0,
                "max_stretch": 1.0,
                "p95_strain": 0.0,
                "max_angle_change": 0.0,
                "marked": 0,
            }

        v_tri = vertices[self.focus_tris]
        e1 = v_tri[:, 1] - v_tri[:, 0]
        e2 = v_tri[:, 2] - v_tri[:, 0]
        local_d = np.stack((e1, e2), axis=-1)
        cross = np.cross(e1, e2)
        area = np.linalg.norm(cross, axis=1)
        normals = cross / np.maximum(area[:, None], 1e-12)

        singular = np.linalg.svd(local_d @ self.inverse, compute_uv=False)
        relative_area = area / self.rest_area
        strain = np.max(np.abs(singular - 1.0), axis=1)
        risky = (singular[:, 0] > 2.0) | (singular[:, 1] < 0.4) | (relative_area < 0.1)

        if len(self.edge_a) > 0:
            dots = np.clip((normals[self.edge_a] * normals[self.edge_b]).sum(axis=1), -1.0, 1.0)
            angle_change = np.abs(np.degrees(np.arccos(dots)) - self.rest_angles)
            max_angle = float(angle_change.max())
            severe = angle_change > 60.0
            if np.any(severe):
                risky[self.edge_a[severe]] = True
                risky[self.edge_b[severe]] = True
        else:
            max_angle = 0.0

        return {
            "min_area": float(relative_area.min()),
            "min_stretch": float(singular[:, 1].min()),
            "max_stretch": float(singular[:, 0].max()),
            "p95_strain": float(np.quantile(strain, 0.95)),
            "max_angle_change": max_angle,
            "marked": int(risky.sum()),
        }


def quality_regression(reference: dict[str, float | int], candidate: dict[str, float | int]) -> dict[str, float | int]:
    """计算候选姿态相对基线姿态的严格单向形变退步量。"""
    return {
        "area": max(0.0, float(reference["min_area"]) - float(candidate["min_area"])),
        "compression": max(0.0, float(reference["min_stretch"]) - float(candidate["min_stretch"])),
        "stretch": max(0.0, float(candidate["max_stretch"]) - float(reference["max_stretch"])),
        "angle": max(0.0, float(candidate["max_angle_change"]) - float(reference["max_angle_change"])),
        "marked": max(0, int(candidate["marked"]) - int(reference["marked"])),
    }


class SimplexSmoothnessContext:
    """预计算的局部边图上下文，用于快速计算 K 骨单纯形权重的空间平滑度。"""

    def __init__(
        self,
        triangles: np.ndarray,
        weights: np.ndarray,
        region: np.ndarray,
        active_bones: Sequence[int],
        min_active_sum: float = 1e-10,
    ):
        region_idx = np.asarray(region, dtype=np.int32)
        bone_idx = np.asarray(active_bones, dtype=np.int32)
        self.region = region_idx

        all_sub = weights[:, bone_idx]
        all_totals = all_sub.sum(axis=1)
        valid_v = all_totals > min_active_sum
        self.base_shares = np.zeros((len(weights), len(bone_idx)), dtype=np.float64)
        self.base_shares[valid_v] = all_sub[valid_v] / all_totals[valid_v, None]

        if len(region_idx) == 0:
            self.edge_a = np.empty(0, dtype=np.int32)
            self.edge_b = np.empty(0, dtype=np.int32)
            return

        region_mask = np.zeros(len(weights), dtype=bool)
        region_mask[region_idx] = True
        inc_tris = triangles[region_mask[triangles].any(axis=1)]
        edges: set[tuple[int, int]] = set()
        for tri in inc_tris.tolist():
            for c in range(3):
                u, v = tri[c], tri[(c + 1) % 3]
                edge = (u, v) if u < v else (v, u)
                if (region_mask[u] or region_mask[v]) and valid_v[u] and valid_v[v]:
                    edges.add(edge)

        if edges:
            arr = np.asarray(sorted(edges), dtype=np.int32)
            self.edge_a = arr[:, 0]
            self.edge_b = arr[:, 1]
        else:
            self.edge_a = np.empty(0, dtype=np.int32)
            self.edge_b = np.empty(0, dtype=np.int32)

    def evaluate(self, candidate_shares: np.ndarray) -> float:
        if len(self.edge_a) == 0:
            return 0.0
        current = self.base_shares.copy()
        current[self.region] = candidate_shares
        diff = current[self.edge_a] - current[self.edge_b]
        # 乘以 0.5 使 K=2 时的平滑度量纲与原双骨标量分数完全一致
        return float(0.5 * np.mean(np.sum(diff * diff, axis=1)))
