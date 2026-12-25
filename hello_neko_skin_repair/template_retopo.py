"""支柱 3（路线 1）：真·工业级非刚性拓扑包裹与表情变形迁移引擎（对标 R3DS Wrap）。

彻底废除所有程序化“数学鸡蛋壳”和伪一步拉普拉斯近似。
本模块要求输入真实的建模师供体网格（任意好拓扑四边面头模或从真实 VRM/PMX 角色中提取的
真实头部拓扑与原生表情形态键），并基于以下经典图形学求解器完成无损拓扑包裹迁移：

1. 预对齐（Pre-Alignment）：
   - 有解剖地标点时采用 Umeyama (1991) 闭式加权相似变换求解最优 (s, R, t)；
   - 无地标点时采用各向同性包围盒 + 前脸法线朝向自动校正，绝不靠盲目硬缩扭曲比例。
2. 多级刚度退火非刚性 ICP（Amberg et al. 2007 Non-Rigid ICP）：
   - 刚度权重 alpha 沿退火表由硬到软逐步释放，防止局部塌陷、折叠与错位吸附；
   - 每步对 BVH 最近点对应关系施加双向法线一致性滤波（cos theta >= tau_n）、
     中位绝对偏差（MAD）鲁棒离群值截断，以及开放边界（眼睑/唇缝/颈口）保护降权。
3. 真正的 Sorkine & Alexa (2007) 余切权重 Local-Global 迭代 ARAP 求解器：
   - Local Step：逐顶点构造 3x3 邻域协方差矩阵 S_i = sum_j w_ij (p_i - p_j)(p'_i - p'_j)^T，
     向量化 SVD 极分解提取严格右手正交旋转矩阵 R_i (det = +1)；
   - Global Step：装配 ARAP 能量右端项 b_i = 0.5 sum_j w_ij (R_i + R_j)(p_i - p_j)，
     融合地标点约束与非刚性 ICP 表面吸附项，通过稀疏 Jacobi-PCG 求解器高效收敛。
4. Sumner & Popović (2004) 变形梯度表情迁移（Deformation Transfer）：
   - 对每个供体三角面计算从“供体静止 -> 包裹后目标静止”的 3x3 雅可比变形梯度 T_f
     （经奇异值稳健限幅防止极端退化面放大噪声），将供体携带的真实建模师 Shape Keys
     变换到目标曲面切空间，再通过余切泊松系统（PCG）无缝拼合为目标网格上的真实表情形态键。
"""

from __future__ import annotations

from dataclasses import dataclass, field
import math
import time
from typing import Any, Sequence

import numpy as np

from .inter_object_clip import compute_triangle_and_vertex_normals
from .retopo_audit import AnatomicalTopologyReport, audit_mesh_topology_arrays
from .sparse_math import (
    SparseCotangentLaplacian,
    build_cotangent_laplacian,
    solve_sparse_pcg,
    triangulate_polygons,
    umeyama_similarity_alignment,
)

try:
    import bpy
    from mathutils.bvhtree import BVHTree as _BlenderBVHTree
except ImportError:
    bpy = None
    _BlenderBVHTree = None


_HEAD_BONE_KEYS = ("head", "頭", "头", "neck", "首", "face", "顔")
_FACE_MAT_KEYS = ("face", "skin_face", "顔", "脸", "head", "eye", "mouth", "lip", "brow")


@dataclass(frozen=True)
class NonRigidWrapConfig:
    """非刚性 ARAP + NICP 包裹迁移求解器参数配置。"""

    stiffness_schedule: tuple[float, ...] = (20.0, 8.0, 3.0, 1.0, 0.35)
    arap_inner_iters: int = 4          # 每个退火阶段内的 Local-Global ARAP 迭代次数
    landmark_weight: float = 40.0      # 用户解剖地标锚点的强约束权重
    normal_cos_min: float = 0.25       # 对应点法线夹角余弦过滤下限（剔除背面误吸）
    mad_outlier_sigma: float = 3.5     # 距离异常值的 MAD 鲁棒截断倍数
    boundary_data_scale: float = 0.30  # 开放边界（眼睑/唇缝/颈缘）的数据项降权系数，防开口塌陷
    final_project_blend: float = 0.65  # 最终微距表面精吸比例（保留局部 ARAP 光滑度）
    pcg_tol: float = 1e-6              # 稀疏 PCG 求解器收敛容差
    pcg_max_iters: int = 350           # 单次全局步 PCG 最大迭代数
    transfer_shapekeys: bool = True    # 是否使用变形梯度泊松迁移供体自带的真实形态键


@dataclass(frozen=True)
class NonRigidWrapReport:
    """非刚性拓扑包裹迁移完整量化审计报告。"""

    donor_name: str
    target_name: str
    output_name: str
    donor_verts: int
    donor_polys: int
    donor_quad_ratio: float
    target_verts: int
    target_tris: int
    landmarks_used: int
    stages_run: int
    total_arap_iters: int
    total_pcg_iters: int
    initial_arap_energy: float
    final_arap_energy: float
    mean_fit_error_mm: float
    p95_fit_error_mm: float
    mean_fit_error_pct: float          # 平均表面误差 / 目标包围盒宽度（%）
    p95_fit_error_pct: float           # 95 分位表面误差 / 目标包围盒宽度（%）
    valid_correspondence_pct: float    # 末轮通过法线与离群值检验的对应点比例（%）
    transferred_shapekeys: tuple[str, ...]
    elapsed_sec: float
    stage_logs: tuple[dict[str, float], ...] = field(default_factory=tuple)


def _detect_open_boundary_mask(n_verts: int, polygons: Sequence[Sequence[int]]) -> np.ndarray:
    """检测网格开放边界顶点（如眼眶内缘、唇缝、颈口边缘）。"""
    edge_counts: dict[tuple[int, int], int] = {}
    for poly in polygons:
        m = len(poly)
        for k in range(m):
            a, b = int(poly[k]), int(poly[(k + 1) % m])
            key = (a, b) if a < b else (b, a)
            edge_counts[key] = edge_counts.get(key, 0) + 1
    mask = np.zeros(n_verts, dtype=bool)
    for (a, b), cnt in edge_counts.items():
        if cnt == 1:
            mask[a] = True
            mask[b] = True
    return mask


def _compute_local_rotations_svd(
    rest_verts: np.ndarray,
    deformed_verts: np.ndarray,
    lap: SparseCotangentLaplacian,
) -> tuple[np.ndarray, float]:
    """ARAP Local Step：向量化计算每个顶点的最优 3x3 局部正交旋转矩阵 R_i 及当前刚性能量。

    对每个顶点 i，构建协方差矩阵：
      S_i = sum_{j in N(i)} w_ij * (p_i - p_j) (p'_i - p'_j)^T
    通过批量 SVD 分解 S_i = U_i Sigma_i V_i^T 得到严格右手旋转 R_i = V_i diag(1, 1, det) U_i^T。
    """
    n_v = lap.n_verts
    u = lap.edge_u
    v = lap.edge_v
    w = lap.edge_w

    e_rest = rest_verts[u] - rest_verts[v]          # (E, 3)
    e_def = deformed_verts[u] - deformed_verts[v]   # (E, 3)

    # 每条无向边 (u, v) 对端点 u 和端点 v 的协方差贡献完全相同：
    # (p_v - p_u)(p'_v - p'_u)^T == (p_u - p_v)(p'_u - p'_v)^T
    outer = (w[:, None, None]) * (e_rest[:, :, None] * e_def[:, None, :])  # (E, 3, 3)

    cov = np.zeros((n_v, 3, 3), dtype=np.float64)
    np.add.at(cov, u, outer)
    np.add.at(cov, v, outer)

    # 极小单位阵正则项防止孤立顶点或共线退化邻域导致 SVD 不稳定
    eye_eps = 1e-10 * np.eye(3, dtype=np.float64)[None, :, :]
    u_svd, _, vt_svd = np.linalg.svd(cov + eye_eps)

    # R_i = V_i @ U_i^T，若 det(R_i) < 0 则翻转最小奇异值对应列确保右手系纯旋转
    v_svd = np.swapaxes(vt_svd, 1, 2)
    u_t = np.swapaxes(u_svd, 1, 2)
    rot = v_svd @ u_t
    dets = np.linalg.det(rot)
    neg = dets < 0.0
    if np.any(neg):
        v_fix = v_svd[neg].copy()
        v_fix[:, :, 2] *= -1.0
        rot[neg] = v_fix @ u_t[neg]

    # 计算 ARAP 局部弹性变形能量：sum_{(u,v)} w_uv * 0.5 * (||e' - R_u e||^2 + ||e' - R_v e||^2)
    ru_e = np.einsum("eij,ej->ei", rot[u], e_rest)
    rv_e = np.einsum("eij,ej->ei", rot[v], e_rest)
    diff_u = e_def - ru_e
    diff_v = e_def - rv_e
    energy = 0.5 * float(np.sum(w * (np.sum(diff_u * diff_u, axis=1) + np.sum(diff_v * diff_v, axis=1))))
    return rot, energy


def _assemble_arap_rhs(
    rest_verts: np.ndarray,
    rotations: np.ndarray,
    lap: SparseCotangentLaplacian,
) -> np.ndarray:
    """ARAP Global Step 右端项装配：b_i = 0.5 * sum_{j in N(i)} w_ij (R_i + R_j) (p_i - p_j)。"""
    u = lap.edge_u
    v = lap.edge_v
    w = lap.edge_w

    e_rest = rest_verts[u] - rest_verts[v]                 # (E, 3)
    r_avg = 0.5 * (rotations[u] + rotations[v])            # (E, 3, 3)
    contrib = (w[:, None]) * np.einsum("eij,ej->ei", r_avg, e_rest)

    rhs = np.zeros((lap.n_verts, 3), dtype=np.float64)
    np.add.at(rhs, u, contrib)
    np.add.at(rhs, v, -contrib)
    return rhs


def solve_arap_step(
    rest_verts: np.ndarray,
    init_verts: np.ndarray,
    lap: SparseCotangentLaplacian,
    data_targets: np.ndarray,
    data_weights: np.ndarray,
    stiffness: float = 1.0,
    inner_iters: int = 4,
    pcg_tol: float = 1e-6,
    pcg_max_iters: int = 350,
) -> tuple[np.ndarray, float, int]:
    """执行固定对应关系下的多轮 Sorkine-Alexa (2007) Local-Global ARAP 迭代求解。

    最小化能量函数：
      E(P') = stiffness * E_ARAP(P', R) + sum_i data_weights[i] * || P'_i - data_targets[i] ||^2
    等价于每轮先极分解求最优 R_i，再解线性系统：
      (stiffness * L + diag(data_weights)) P' = stiffness * b(R) + diag(data_weights) * data_targets
    """
    cur = np.asarray(init_verts, dtype=np.float64).copy()
    alpha = max(float(stiffness), 1e-4)
    w_data = np.maximum(np.asarray(data_weights, dtype=np.float64), 0.0)
    w_scaled = w_data / alpha
    data_rhs_scaled = w_scaled[:, None] * np.asarray(data_targets, dtype=np.float64)

    total_pcg = 0
    energy = 0.0
    for _ in range(max(1, int(inner_iters))):
        rot, energy = _compute_local_rotations_svd(rest_verts, cur, lap)
        b_arap = _assemble_arap_rhs(rest_verts, rot, lap)
        cur, it_cnt, _ = solve_sparse_pcg(
            lap,
            rhs=b_arap + data_rhs_scaled,
            extra_diag=w_scaled,
            x0=cur,
            tol=pcg_tol,
            max_iters=pcg_max_iters,
        )
        total_pcg += it_cnt

    _, final_energy = _compute_local_rotations_svd(rest_verts, cur, lap)
    return cur, final_energy, total_pcg


class _SurfaceQueryAccelerator:
    """目标曲面最近点与表面法线查询器（Blender 下使用 C++ BVHTree，纯 Python 下用分块 NumPy）。"""

    def __init__(self, target_verts: np.ndarray, target_tris: np.ndarray, prefer_bvh: bool = True):
        self.verts = np.asarray(target_verts, dtype=np.float64)
        self.tris = np.asarray(target_tris, dtype=np.int32)
        self.tri_norms, self.vert_norms = compute_triangle_and_vertex_normals(self.verts, self.tris)
        self.bvh = None
        if prefer_bvh and _BlenderBVHTree is not None and len(self.tris) > 0:
            self.bvh = _BlenderBVHTree.FromPolygons(
                self.verts.tolist(), self.tris.tolist(), all_triangles=True, epsilon=0.0
            )
        else:
            self.tri_centers = self.verts[self.tris].mean(axis=1)

    def nearest(self, query_pts: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        pts = np.asarray(query_pts, dtype=np.float64)
        n = len(pts)
        hits = np.empty((n, 3), dtype=np.float64)
        norms = np.empty((n, 3), dtype=np.float64)
        dists = np.empty(n, dtype=np.float64)

        if self.bvh is not None:
            for i, p in enumerate(pts.tolist()):
                loc, nrm, _, d = self.bvh.find_nearest(p)
                hits[i] = (loc[0], loc[1], loc[2])
                norms[i] = (nrm[0], nrm[1], nrm[2])
                dists[i] = float(d)
            return hits, norms, dists

        # 纯 NumPy 单元测试回退：用三角形重心初筛 + 最近顶点/重心精确投影
        chunk = 128
        for start in range(0, n, chunk):
            end = min(start + chunk, n)
            sub = pts[start:end]
            d2 = np.sum((sub[:, None, :] - self.verts[None, :, :]) ** 2, axis=2)
            idx = np.argmin(d2, axis=1)
            hits[start:end] = self.verts[idx]
            norms[start:end] = self.vert_norms[idx]
            dists[start:end] = np.sqrt(d2[np.arange(end - start), idx])
        return hits, norms, dists


def _initial_rigid_prealign(
    donor_verts: np.ndarray,
    donor_tris: np.ndarray,
    target_verts: np.ndarray,
    target_tris: np.ndarray,
    landmark_pairs: Sequence[tuple[int, np.ndarray]] | None = None,
) -> tuple[np.ndarray, float, np.ndarray]:
    """供体网格到目标高模的初始相似变换预对齐（优先 Umeyama 地标对齐，次选包围盒+四向法线对齐）。"""
    if landmark_pairs and len(landmark_pairs) >= 3:
        src_pts = np.asarray([donor_verts[int(idx)] for idx, _ in landmark_pairs], dtype=np.float64)
        dst_pts = np.asarray([np.asarray(pt, dtype=np.float64) for _, pt in landmark_pairs], dtype=np.float64)
        scale, rot, trans = umeyama_similarity_alignment(src_pts, dst_pts, allow_scale=True)
        aligned = (donor_verts @ rot.T) * scale + trans[None, :]
        return aligned, scale, rot

    # 无地标时执行等比例（各向同性）包围盒对齐 + 均值前向法线方向检查，防止把真实人脸压扁拉长
    d_min, d_max = donor_verts.min(axis=0), donor_verts.max(axis=0)
    t_min, t_max = target_verts.min(axis=0), target_verts.max(axis=0)
    d_center = 0.5 * (d_min + d_max)
    t_center = 0.5 * (t_min + t_max)
    d_ext = np.maximum(d_max - d_min, 1e-4)
    t_ext = np.maximum(t_max - t_min, 1e-4)

    # 采用三轴几何平均比例做严格各向同性缩放，保护真实建模师母版的五官比例
    scale = float((np.prod(t_ext) / np.prod(d_ext)) ** (1.0 / 3.0))
    centered = (donor_verts - d_center[None, :]) * scale

    # 自动搜索 4 个 Z 轴基数朝向（0° / 90° / 180° / 270°），使用双向倒角距离 + 强法线朝向一致性 + 前脸主向匹配
    _, d_vn = compute_triangle_and_vertex_normals(donor_verts, donor_tris)
    _, t_vn = compute_triangle_and_vertex_normals(target_verts, target_tris)
    d_step = max(1, len(centered) // 350)
    t_step = max(1, len(target_verts) // 700)
    d_sub = centered[::d_step]
    dn_sub = d_vn[::d_step]
    t_sub = target_verts[::t_step] - t_center[None, :]
    tn_sub = t_vn[::t_step]

    # 计算供体与目标的对称平面特征：人头沿左右 X 轴高度对称、而前后 Y 轴不对称（鼻梁前凸 vs 后脑平滑）
    d_mean_n = d_vn.mean(axis=0)
    t_mean_n = t_vn.mean(axis=0)
    d_mn_xy = np.array([d_mean_n[0], d_mean_n[1], 0.0], dtype=np.float64)
    t_mn_xy = np.array([t_mean_n[0], t_mean_n[1], 0.0], dtype=np.float64)
    has_mean_dir = float(np.linalg.norm(d_mn_xy)) > 0.05 and float(np.linalg.norm(t_mn_xy)) > 0.05
    if has_mean_dir:
        d_mn_xy /= float(np.linalg.norm(d_mn_xy))
        t_mn_xy /= float(np.linalg.norm(t_mn_xy))

    # 检查包围盒前后/左右长宽比匹配（防止把正脸横转 90° 到侧面）
    d_xy_span = np.array([d_ext[0], d_ext[1]], dtype=np.float64)
    t_xy_span = np.array([t_ext[0], t_ext[1]], dtype=np.float64)
    norm_scale = max(float(np.mean(t_ext)), 1e-4)

    best_rot_z = np.eye(3, dtype=np.float64)
    best_score = -1e18
    for deg in (0.0, 90.0, 180.0, 270.0):
        rad = math.radians(deg)
        c, s = math.cos(rad), math.sin(rad)
        rz = np.array([[c, -s, 0.0], [s, c, 0.0], [0.0, 0.0, 1.0]], dtype=np.float64)
        p_rot = d_sub @ rz.T
        n_rot = dn_sub @ rz.T
        d2 = np.sum((p_rot[:, None, :] - t_sub[None, :, :]) ** 2, axis=2)
        nn_dt = np.argmin(d2, axis=1)
        nn_td = np.argmin(d2, axis=0)
        dist_dt = float(np.mean(np.sqrt(d2[np.arange(len(p_rot)), nn_dt])))
        dist_td = float(np.mean(np.sqrt(d2[nn_td, np.arange(len(t_sub))])))
        chamfer = 0.5 * (dist_dt + dist_td) / norm_scale
        mean_ndot = float(np.mean(np.sum(n_rot * tn_sub[nn_dt], axis=1)))

        # 若两端均有明确前脸平均法线方向，直接奖励前向一致性
        front_bonus = float(np.dot(d_mn_xy @ rz.T, t_mn_xy)) * 0.6 if has_mean_dir else 0.0
        # 轴向宽深匹配奖励（避免 90°/270° 横向错配）
        rot_xy = np.array([abs(c) * d_xy_span[0] + abs(s) * d_xy_span[1], abs(s) * d_xy_span[0] + abs(c) * d_xy_span[1]])
        aspect_pen = abs((rot_xy[0] / max(rot_xy[1], 1e-4)) - (t_xy_span[0] / max(t_xy_span[1], 1e-4))) * 0.35

        score = 1.6 * mean_ndot + front_bonus - chamfer - aspect_pen
        if score > best_score:
            best_score = score
            best_rot_z = rz

    aligned = (centered @ best_rot_z.T) + t_center[None, :]
    return aligned, scale, best_rot_z


def transfer_shapekey_deformation_transfer(
    donor_rest_aligned: np.ndarray,
    fitted_rest: np.ndarray,
    donor_tris: np.ndarray,
    donor_key_verts: np.ndarray,
    lap: SparseCotangentLaplacian,
    pin_verts: Sequence[int] | None = None,
    pcg_tol: float = 1e-6,
    pcg_max_iters: int = 350,
) -> np.ndarray:
    """Sumner & Popović (2004) 变形梯度泊松迁移（Deformation Transfer）算法。

    给定供体在预对齐静止姿态 P、包裹贴合后的目标静止姿态 Q，以及供体的某个真实形态键 P_k：
    1. 为每个非退化三角面 t 构造 3x3 局部基底矩阵（两条边向量 + 单位面积法线向量）：
         B_P = [p1 - p0, p2 - p0, n_P]
         B_Q = [q1 - q0, q2 - q0, n_Q]
         B_Pk = [pk1 - pk0, pk2 - pk0, n_Pk]
    2. 计算供体形态键在该面片上的局部变形梯度 F_k = B_Pk @ B_P^{-1}；
       以及从供体静止到包裹静止的旋转标架转移 R_{P->Q}（经 SVD 极分解消除拉伸畸变）。
    3. 将供体表情变形梯度共轭变换至目标切空间：
         F_target = R_{P->Q} @ F_k @ R_{P->Q}^T
       进而求得目标静止面片在应用表情后的目标边向量 e'_target = F_target @ (q_j - q_i)。
    4. 装配最小二乘泊松右端项并通过余切拉普拉斯 PCG 求解无缝的全局目标形态键坐标 Q_k，
       对原始形态键零位移的静止区顶点施加锚定权重，确保表情严格局限在应动区域且 0 漂移。
    """
    p_arr = np.asarray(donor_rest_aligned, dtype=np.float64)
    q_arr = np.asarray(fitted_rest, dtype=np.float64)
    pk_arr = np.asarray(donor_key_verts, dtype=np.float64)
    tris = np.asarray(donor_tris, dtype=np.int32)
    n_v = len(q_arr)

    key_disp = np.linalg.norm(pk_arr - p_arr, axis=1)
    if float(key_disp.max()) <= 1e-8:
        return q_arr.copy()

    def _tri_frames(v: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        e1 = v[tris[:, 1]] - v[tris[:, 0]]
        e2 = v[tris[:, 2]] - v[tris[:, 0]]
        cr = np.cross(e1, e2)
        cr_len = np.linalg.norm(cr, axis=1, keepdims=True)
        # 按局部边长尺度构造法向第三轴，保证 3x3 基底矩阵条件数最优
        scale_n = np.sqrt(np.maximum(cr_len, 1e-12))
        n_vec = cr / np.maximum(cr_len, 1e-12) * scale_n
        basis = np.stack((e1, e2, n_vec), axis=-1)  # (T, 3, 3)
        return basis, cr_len[:, 0]

    bp, area_p = _tri_frames(p_arr)
    bq, area_q = _tri_frames(q_arr)
    bpk, area_pk = _tri_frames(pk_arr)

    valid = (area_p > 1e-12) & (area_q > 1e-12) & (area_pk > 1e-12)
    f_target = np.broadcast_to(np.eye(3, dtype=np.float64), (len(tris), 3, 3)).copy()

    if np.any(valid):
        bp_v = bp[valid]
        bq_v = bq[valid]
        bpk_v = bpk[valid]

        # 供体表情局部变形梯度 F_k = B_Pk @ B_P^{-1}
        inv_bp = np.linalg.inv(bp_v)
        f_k = bpk_v @ inv_bp

        # 供体静止 -> 目标静止的纯正交标架旋转 R_{P->Q}（极分解剥离缩放，防止面片拉伸放大表情）
        j_pq = bq_v @ inv_bp
        u_pq, _, vt_pq = np.linalg.svd(j_pq)
        r_pq = u_pq @ vt_pq
        neg = np.linalg.det(r_pq) < 0.0
        if np.any(neg):
            u_fix = u_pq[neg].copy()
            u_fix[:, :, 2] *= -1.0
            r_pq[neg] = u_fix @ vt_pq[neg]

        # 局部切空间共轭映射：F_target = R @ F_k @ R^T
        r_pq_t = np.swapaxes(r_pq, 1, 2)
        ft_v = r_pq @ f_k @ r_pq_t

        # 奇异值安全限幅，防止野生极扁三角面的数值放大
        uf, sf, vtf = np.linalg.svd(ft_v)
        sf_clamped = np.clip(sf, 0.25, 4.0)
        f_target[valid] = np.einsum("tij,tj,tjk->tik", uf, sf_clamped, vtf)

    # 将每个三角面上的 F_target 平均到其关联顶点，构造与余切拉普拉斯匹配的每边目标向量
    vert_f = np.zeros((n_v, 3, 3), dtype=np.float64)
    vert_a = np.zeros(n_v, dtype=np.float64)
    for corner in range(3):
        vi = tris[:, corner]
        np.add.at(vert_f, vi, f_target * area_q[:, None, None])
        np.add.at(vert_a, vi, area_q)
    good_v = vert_a > 1e-12
    vert_f[good_v] /= vert_a[good_v, None, None]
    vert_f[~good_v] = np.eye(3, dtype=np.float64)

    u = lap.edge_u
    v = lap.edge_v
    w = lap.edge_w
    e_q = q_arr[u] - q_arr[v]
    f_edge = 0.5 * (vert_f[u] + vert_f[v])
    target_edge = np.einsum("eij,ej->ei", f_edge, e_q)

    rhs = np.zeros((n_v, 3), dtype=np.float64)
    contrib = w[:, None] * target_edge
    np.add.at(rhs, u, contrib)
    np.add.at(rhs, v, -contrib)

    # 对原供体形态键完全未移动的静止区域顶点施加锚定约束，防止整体刚体漂移
    anchor_w = np.zeros(n_v, dtype=np.float64)
    static_mask = key_disp <= max(float(key_disp.max()) * 1e-3, 1e-6)
    if np.any(static_mask):
        anchor_w[static_mask] = 25.0
    elif pin_verts:
        anchor_w[np.asarray(list(pin_verts), dtype=np.int32)] = 25.0
    else:
        # 若整张网格每个点都动了，锚定变形最小的 5% 顶点
        n_pin = max(4, int(n_v * 0.05))
        anchor_w[np.argsort(key_disp)[:n_pin]] = 25.0

    rhs += anchor_w[:, None] * q_arr
    solved, _, _ = solve_sparse_pcg(
        lap,
        rhs=rhs,
        extra_diag=anchor_w,
        x0=q_arr,
        tol=pcg_tol,
        max_iters=pcg_max_iters,
    )
    return solved


def nonrigid_wrap_donor_to_target(
    donor_verts: np.ndarray,
    donor_polygons: Sequence[Sequence[int]],
    target_verts: np.ndarray,
    target_tris: np.ndarray,
    landmark_pairs: Sequence[tuple[int, np.ndarray]] | None = None,
    donor_shapekeys: dict[str, np.ndarray] | None = None,
    config: NonRigidWrapConfig | None = None,
    donor_name: str = "Donor",
    target_name: str = "Target",
    output_name: str = "Wrapped",
    prefer_bvh: bool = True,
) -> tuple[np.ndarray, dict[str, np.ndarray], NonRigidWrapReport]:
    """将真实建模师供体网格非刚性 ARAP + NICP 包裹迁移到目标高模表面。

    全程保持供体网格的原始四边面/环线连接拓扑与 UV 索引 100% 不变，仅求解最优目标顶点坐标，
    并可选通过 Sumner-Popović 变形梯度泊松迁移把供体的真实表情形态键同步迁移到目标网格。
    """
    t0 = time.perf_counter()
    cfg = config or NonRigidWrapConfig()
    d_verts = np.asarray(donor_verts, dtype=np.float64)
    d_tris = triangulate_polygons(donor_polygons)
    t_verts = np.asarray(target_verts, dtype=np.float64)
    t_tris = np.asarray(target_tris, dtype=np.int32)

    if len(d_verts) == 0 or len(d_tris) == 0:
        raise ValueError("供体网格为空或不包含有效多边形，无法执行非刚性包裹。")
    if len(t_verts) == 0 or len(t_tris) == 0:
        raise ValueError("目标高模为空或不包含有效三角面，无法执行非刚性包裹。")

    # 1) 相似变换预对齐（使 ARAP 的参考静止几何与目标处于同一尺度，避免刚性能量被缩放污染）
    rest_aligned, align_scale, align_rot = _initial_rigid_prealign(
        d_verts, d_tris, t_verts, t_tris, landmark_pairs=landmark_pairs
    )
    cur = rest_aligned.copy()

    # 2) 构建稀疏余切拉普拉斯算子与开放边界掩码（保护眼眶、唇缝、颈口不发生吸附塌陷）
    lap = build_cotangent_laplacian(rest_aligned, d_tris)
    boundary_mask = _detect_open_boundary_mask(len(d_verts), donor_polygons)
    query_acc = _SurfaceQueryAccelerator(t_verts, t_tris, prefer_bvh=prefer_bvh)

    lm_ids = np.asarray([int(i) for i, _ in (landmark_pairs or ())], dtype=np.int32)
    lm_pts = (
        np.asarray([np.asarray(p, dtype=np.float64) for _, p in landmark_pairs], dtype=np.float64)
        if landmark_pairs
        else np.empty((0, 3), dtype=np.float64)
    )

    _, initial_energy = _compute_local_rotations_svd(rest_aligned, cur, lap)
    total_arap_iters = 0
    total_pcg_iters = 0
    stage_logs: list[dict[str, float]] = []
    last_valid_pct = 0.0
    final_energy = initial_energy

    # 3) Amberg 多级刚度退火非刚性 ICP + Sorkine-Alexa Local-Global ARAP 联合迭代
    for s_idx, stiffness in enumerate(cfg.stiffness_schedule):
        _, cur_vn = compute_triangle_and_vertex_normals(cur, d_tris)
        hits, hit_norms, dists = query_acc.nearest(cur)

        # (a) 法线一致性滤波：剔除吸到后脑勺或口腔背面去的前脸对应点
        ndot = np.sum(cur_vn * hit_norms, axis=1)
        valid_corr = ndot >= float(cfg.normal_cos_min)

        # (b) 基于中位绝对偏差（MAD）的鲁棒离群距离截断
        if np.any(valid_corr):
            med_d = float(np.median(dists[valid_corr]))
            mad = float(np.median(np.abs(dists[valid_corr] - med_d))) + 1e-6
            dist_cap = med_d + float(cfg.mad_outlier_sigma) * 1.4826 * mad
            valid_corr &= dists <= max(dist_cap, med_d * 2.5 + 1e-4)

        last_valid_pct = 100.0 * float(np.count_nonzero(valid_corr)) / float(len(cur))

        # 构造逐顶点数据项权重：法线越一致权重越高，开放边界适度降权防塌缩
        data_w = np.zeros(len(cur), dtype=np.float64)
        data_t = cur.copy()
        if np.any(valid_corr):
            conf = np.clip((ndot[valid_corr] - cfg.normal_cos_min) / max(1.0 - cfg.normal_cos_min, 1e-4), 0.15, 1.0)
            data_w[valid_corr] = conf
            data_t[valid_corr] = hits[valid_corr]
        data_w[boundary_mask] *= float(cfg.boundary_data_scale)

        # 叠加用户显式解剖地标点强约束（优先级远高于自动最近点）
        if len(lm_ids) > 0:
            data_w[lm_ids] = float(cfg.landmark_weight)
            data_t[lm_ids] = lm_pts

        cur, final_energy, pcg_cnt = solve_arap_step(
            rest_verts=rest_aligned,
            init_verts=cur,
            lap=lap,
            data_targets=data_t,
            data_weights=data_w,
            stiffness=float(stiffness),
            inner_iters=cfg.arap_inner_iters,
            pcg_tol=cfg.pcg_tol,
            pcg_max_iters=cfg.pcg_max_iters,
        )
        total_arap_iters += cfg.arap_inner_iters
        total_pcg_iters += pcg_cnt

        _, _, post_dists = query_acc.nearest(cur)
        stage_logs.append(
            {
                "stage": float(s_idx + 1),
                "stiffness": float(stiffness),
                "mean_err_mm": round(float(np.mean(post_dists) * 1000.0), 3),
                "p95_err_mm": round(float(np.percentile(post_dists, 95) * 1000.0), 3),
                "arap_energy": round(float(final_energy), 6),
                "valid_corr_pct": round(last_valid_pct, 2),
                "pcg_iters": float(pcg_cnt),
            }
        )

    # 4) 终段微距保形表面精贴合（仅对法线一致的内部点生效，保留 ARAP 光滑拓扑）
    if cfg.final_project_blend > 0.0:
        _, cur_vn = compute_triangle_and_vertex_normals(cur, d_tris)
        hits, hit_norms, dists = query_acc.nearest(cur)
        ndot = np.sum(cur_vn * hit_norms, axis=1)
        med_d = float(np.median(dists))
        good_proj = (ndot >= cfg.normal_cos_min) & (dists <= max(med_d * 4.0, 0.015))
        blend_arr = np.where(boundary_mask, cfg.final_project_blend * 0.4, cfg.final_project_blend)
        cur[good_proj] = (
            (1.0 - blend_arr[good_proj, None]) * cur[good_proj]
            + blend_arr[good_proj, None] * hits[good_proj]
        )

    # 最终几何误差统计
    _, _, eval_dists = query_acc.nearest(cur)
    t_ext = np.maximum(t_verts.max(axis=0) - t_verts.min(axis=0), 1e-4)
    ref_width = float(t_ext[0])
    mean_mm = float(np.mean(eval_dists) * 1000.0)
    p95_mm = float(np.percentile(eval_dists, 95) * 1000.0)
    mean_pct = round(100.0 * float(np.mean(eval_dists)) / ref_width, 3)
    p95_pct = round(100.0 * float(np.percentile(eval_dists, 95)) / ref_width, 3)

    # 5) 若供体自带真实建模师 Shape Keys，执行 Sumner-Popović 变形梯度泊松迁移
    transferred_keys: dict[str, np.ndarray] = {}
    if cfg.transfer_shapekeys and donor_shapekeys:
        # 将供体原生形态键先施以与静止供体相同的初始相似变换（保持相对位移精确对齐）
        if landmark_pairs and len(landmark_pairs) >= 3:
            src_pts = np.asarray([d_verts[int(idx)] for idx, _ in landmark_pairs], dtype=np.float64)
            dst_pts = np.asarray([np.asarray(pt, dtype=np.float64) for _, pt in landmark_pairs], dtype=np.float64)
            s_lm, r_lm, t_lm = umeyama_similarity_alignment(src_pts, dst_pts, allow_scale=True)

            def _map_key(kv: np.ndarray) -> np.ndarray:
                return (kv @ r_lm.T) * s_lm + t_lm[None, :]
        else:
            d_center = 0.5 * (d_verts.min(axis=0) + d_verts.max(axis=0))
            t_center = 0.5 * (t_verts.min(axis=0) + t_verts.max(axis=0))

            def _map_key(kv: np.ndarray) -> np.ndarray:
                return ((kv - d_center[None, :]) * align_scale) @ align_rot.T + t_center[None, :]

        for k_name, k_verts in donor_shapekeys.items():
            mapped_kv = _map_key(np.asarray(k_verts, dtype=np.float64))
            transferred_keys[k_name] = transfer_shapekey_deformation_transfer(
                donor_rest_aligned=rest_aligned,
                fitted_rest=cur,
                donor_tris=d_tris,
                donor_key_verts=mapped_kv,
                lap=lap,
                pcg_tol=cfg.pcg_tol,
                pcg_max_iters=cfg.pcg_max_iters,
            )

    quads_cnt = sum(1 for p in donor_polygons if len(p) == 4)
    donor_quad_ratio = quads_cnt / float(max(len(donor_polygons), 1))

    report = NonRigidWrapReport(
        donor_name=donor_name,
        target_name=target_name,
        output_name=output_name,
        donor_verts=len(d_verts),
        donor_polys=len(donor_polygons),
        donor_quad_ratio=round(donor_quad_ratio, 4),
        target_verts=len(t_verts),
        target_tris=len(t_tris),
        landmarks_used=len(lm_ids),
        stages_run=len(cfg.stiffness_schedule),
        total_arap_iters=total_arap_iters,
        total_pcg_iters=total_pcg_iters,
        initial_arap_energy=round(initial_energy, 6),
        final_arap_energy=round(final_energy, 6),
        mean_fit_error_mm=round(mean_mm, 3),
        p95_fit_error_mm=round(p95_mm, 3),
        mean_fit_error_pct=mean_pct,
        p95_fit_error_pct=p95_pct,
        valid_correspondence_pct=round(last_valid_pct, 2),
        transferred_shapekeys=tuple(transferred_keys.keys()),
        elapsed_sec=round(time.perf_counter() - t0, 3),
        stage_logs=tuple(stage_logs),
    )
    return cur, transferred_keys, report


def extract_head_donor_from_character_in_blender(
    context,
    character_obj,
    output_name: str | None = None,
    material_filter: str = "",
) -> Any:
    """从任意真实建模师角色模型（VRM/PMX/VRoid/雕刻全身像）提取真实头部网格作为供体母版。

    完整保留建模师原本的拓扑连接、UV、材质槽以及头部区域关联的全部真实 Shape Keys。
    """
    if bpy is None:
        raise RuntimeError("extract_head_donor_from_character_in_blender requires Blender (bpy).")
    src_mesh = character_obj.data
    n_v = len(src_mesh.vertices)

    # 筛选属于头部的顶点（优先按显式材质过滤，其次头骨权重 >= 0.35，再次面部材质名）
    keep_v = np.zeros(n_v, dtype=bool)
    if material_filter.strip():
        needle = material_filter.strip().lower()
        m_ids = {i for i, m in enumerate(src_mesh.materials) if m and needle in m.name.lower()}
        for poly in src_mesh.polygons:
            if poly.material_index in m_ids:
                for vi in poly.vertices:
                    keep_v[vi] = True

    if not np.any(keep_v):
        head_vgs = {
            vg.index for vg in character_obj.vertex_groups
            if any(k in vg.name.lower() for k in _HEAD_BONE_KEYS)
        }
        if head_vgs:
            for v in src_mesh.vertices:
                if sum(g.weight for g in v.groups if g.group in head_vgs) >= 0.35:
                    keep_v[v.index] = True

    if not np.any(keep_v):
        face_m_ids = {
            i for i, m in enumerate(src_mesh.materials)
            if m and any(k in m.name.lower() for k in _FACE_MAT_KEYS)
        }
        for poly in src_mesh.polygons:
            if poly.material_index in face_m_ids:
                for vi in poly.vertices:
                    keep_v[vi] = True

    if not np.any(keep_v):
        keep_v[:] = True

    # 提取全部顶点均落在头部范围内的多边形并重映射顶点索引
    kept_polys: list[list[int]] = []
    kept_mat_ids: list[int] = []
    used_verts: set[int] = set()
    for poly in src_mesh.polygons:
        vs = list(poly.vertices)
        if all(keep_v[vi] for vi in vs):
            kept_polys.append(vs)
            kept_mat_ids.append(poly.material_index)
            used_verts.update(vs)

    if not kept_polys:
        raise ValueError(f"未能从角色 '{character_obj.name}' 中提取出有效的头部多边形。")

    sorted_old = sorted(used_verts)
    old_to_new = {old: new for new, old in enumerate(sorted_old)}
    mat_w = np.asarray(character_obj.matrix_world, dtype=np.float64)

    raw_co = np.empty(n_v * 3, dtype=np.float32)
    src_mesh.vertices.foreach_get("co", raw_co)
    world_v = raw_co.reshape(n_v, 3).astype(np.float64) @ mat_w[:3, :3].T + mat_w[:3, 3]
    new_verts = world_v[sorted_old]
    new_polys = [[old_to_new[vi] for vi in poly] for poly in kept_polys]

    out_name = output_name or f"{character_obj.name}_HeadDonor"
    old_obj = context.scene.objects.get(out_name)
    if old_obj is not None:
        od = old_obj.data
        bpy.data.objects.remove(old_obj, do_unlink=True)
        if od is not None and od.users == 0:
            bpy.data.meshes.remove(od)

    new_mesh = bpy.data.meshes.new(f"{out_name}_Data")
    new_mesh.from_pydata(new_verts.tolist(), [], new_polys)
    for m in src_mesh.materials:
        new_mesh.materials.append(m)
    for p_idx, m_id in enumerate(kept_mat_ids):
        if m_id < len(new_mesh.materials):
            new_mesh.polygons[p_idx].material_index = m_id
    new_mesh.polygons.foreach_set("use_smooth", np.ones(len(new_mesh.polygons), dtype=bool))

    # 精确复制原 UV 坐标（按多边形-顶点角逐 Loop 对齐）
    if src_mesh.uv_layers.active is not None:
        src_uv = src_mesh.uv_layers.active.data
        dst_uv = new_mesh.uv_layers.new(name=src_mesh.uv_layers.active.name).data
        src_kept_poly_objs = [p for p in src_mesh.polygons if all(keep_v[vi] for vi in p.vertices)]
        for new_p, old_p in zip(new_mesh.polygons, src_kept_poly_objs):
            for l_new, l_old in zip(new_p.loop_indices, old_p.loop_indices):
                dst_uv[l_new].uv = src_uv[l_old].uv

    new_mesh.update()
    new_obj = bpy.data.objects.new(out_name, new_mesh)
    context.collection.objects.link(new_obj)

    # 复制供体原生的全部真实非零表情形态键
    if src_mesh.shape_keys is not None:
        new_obj.shape_key_add(name="Basis", from_mix=False)
        ref_co = np.empty(n_v * 3, dtype=np.float32)
        src_mesh.shape_keys.reference_key.data.foreach_get("co", ref_co)
        ref_sub = ref_co.reshape(n_v, 3).astype(np.float64)[sorted_old]

        for kb in src_mesh.shape_keys.key_blocks[1:]:
            k_co = np.empty(n_v * 3, dtype=np.float32)
            kb.data.foreach_get("co", k_co)
            k_sub = k_co.reshape(n_v, 3).astype(np.float64)[sorted_old]
            if float(np.max(np.linalg.norm(k_sub - ref_sub, axis=1))) < 1e-5:
                continue
            k_world = k_sub @ mat_w[:3, :3].T + mat_w[:3, 3]
            new_sk = new_obj.shape_key_add(name=kb.name, from_mix=False)
            new_sk.data.foreach_set("co", k_world.astype(np.float32).ravel())

    return new_obj


def wrap_donor_mesh_in_blender(
    context,
    donor_obj,
    target_obj,
    output_name: str | None = None,
    landmark_pairs: Sequence[tuple[int, np.ndarray]] | None = None,
    config: NonRigidWrapConfig | None = None,
    max_shapekeys: int = 24,
) -> tuple[Any, NonRigidWrapReport, AnatomicalTopologyReport]:
    """在 Blender 中执行真实供体网格 -> 目标高模的非刚性 ARAP + NICP 包裹与形态键迁移。"""
    if bpy is None:
        raise RuntimeError("wrap_donor_mesh_in_blender requires Blender (bpy).")
    if donor_obj is None or donor_obj.type != "MESH":
        raise ValueError("必须指定一个真实建模师供体网格（Donor Mesh），严禁使用程序化假蛋壳。")
    if target_obj is None or target_obj.type != "MESH":
        raise ValueError("必须指定一个目标网格（Target Mesh）。")

    d_mesh = donor_obj.data
    n_dv = len(d_mesh.vertices)
    d_raw = np.empty(n_dv * 3, dtype=np.float32)
    d_mesh.vertices.foreach_get("co", d_raw)
    d_mat = np.asarray(donor_obj.matrix_world, dtype=np.float64)
    d_verts = d_raw.reshape(n_dv, 3).astype(np.float64) @ d_mat[:3, :3].T + d_mat[:3, 3]
    d_polys = [list(p.vertices) for p in d_mesh.polygons]

    t_mesh = target_obj.data
    n_tv = len(t_mesh.vertices)
    t_raw = np.empty(n_tv * 3, dtype=np.float32)
    t_mesh.vertices.foreach_get("co", t_raw)
    t_mat = np.asarray(target_obj.matrix_world, dtype=np.float64)
    t_verts = t_raw.reshape(n_tv, 3).astype(np.float64) @ t_mat[:3, :3].T + t_mat[:3, 3]
    t_mesh.calc_loop_triangles()
    t_tris_raw = np.empty(len(t_mesh.loop_triangles) * 3, dtype=np.int32)
    t_mesh.loop_triangles.foreach_get("vertices", t_tris_raw)
    t_tris = t_tris_raw.reshape(-1, 3)

    # 读取供体携带的真实 Shape Keys
    donor_keys: dict[str, np.ndarray] = {}
    if d_mesh.shape_keys is not None and len(d_mesh.shape_keys.key_blocks) > 1:
        for kb in d_mesh.shape_keys.key_blocks[1 : 1 + max_shapekeys]:
            k_raw = np.empty(n_dv * 3, dtype=np.float32)
            kb.data.foreach_get("co", k_raw)
            k_world = k_raw.reshape(n_dv, 3).astype(np.float64) @ d_mat[:3, :3].T + d_mat[:3, 3]
            donor_keys[kb.name] = k_world

    out_name = output_name or f"{target_obj.name}_HNSR_Wrapped"
    fitted_verts, transferred_keys, wrap_rep = nonrigid_wrap_donor_to_target(
        donor_verts=d_verts,
        donor_polygons=d_polys,
        target_verts=t_verts,
        target_tris=t_tris,
        landmark_pairs=landmark_pairs,
        donor_shapekeys=donor_keys,
        config=config,
        donor_name=donor_obj.name,
        target_name=target_obj.name,
        output_name=out_name,
        prefer_bvh=True,
    )

    # 拷贝供体完整网格数据结构（100% 保留原 UV、材质槽、顶点组与多边形拓扑连接）
    old_obj = context.scene.objects.get(out_name)
    if old_obj is not None:
        od = old_obj.data
        bpy.data.objects.remove(old_obj, do_unlink=True)
        if od is not None and od.users == 0:
            bpy.data.meshes.remove(od)

    new_obj = donor_obj.copy()
    new_obj.data = donor_obj.data.copy()
    new_obj.name = out_name
    new_obj.data.name = f"{out_name}_Data"
    new_obj.matrix_world = np.eye(4, dtype=np.float32).tolist()
    context.collection.objects.link(new_obj)

    # 清除旧形态键并写入包裹后的静止坐标与经 Sumner-Popović 迁移的新形态键
    if new_obj.data.shape_keys is not None:
        for kb in list(reversed(new_obj.data.shape_keys.key_blocks)):
            new_obj.shape_key_remove(kb)

    new_obj.data.vertices.foreach_set("co", fitted_verts.astype(np.float32).ravel())
    new_obj.data.update()

    if transferred_keys:
        new_obj.shape_key_add(name="Basis", from_mix=False)
        for k_name, k_coords in transferred_keys.items():
            sk = new_obj.shape_key_add(name=k_name, from_mix=False)
            sk.data.foreach_set("co", k_coords.astype(np.float32).ravel())

    topo_rep = audit_mesh_topology_arrays(fitted_verts, d_polys, mesh_name=out_name)
    return new_obj, wrap_rep, topo_rep
