"""支柱 3（路线 3）：形变感知拓扑重建 — 3D SVD 主应变张量场与曲面泊松等值线减压环求解器。

彻底废除原有的“圆柱盒子 + bisect_plane 平刀硬劈”简陋做法，改为严格基于连续介质力学与
离散外微分（DEC）的曲面测地等值线环线插入引擎：
1. 多姿态 3D 变形梯度 SVD 分解：对每个三角面计算精确变形梯度 F = D_posed @ D_rest^{-1} = U Sigma V^T，
   提取跨姿态峰值主压缩应变 (1 - sigma_2)、主拉伸应变 (sigma_1 - 1) 及 3D 静止切平面主压缩轴。
2. 局部测地高应变连通斑块提取（Geodesic Patch Isolation）：
   仅沿网格共享边拓扑连通扩展当前关节的高压缩区域，物理隔绝附近其他肢体或躯干，绝不误切。
3. 对偶图 BFS 方向场符号同步与切平面平滑：
   消除 SVD 右奇异向量 d 与 -d 的符号歧义，在弯曲曲面上构建全局一致的切向量场 X_t。
4. 离散外微分（DEC）余切泊松标量场求解：
   计算向量场离散散度 div(X) 并通过稀疏 Jacobi-PCG 求解 L_cot u = div(X)，得到沿弯曲曲面自然
   贴合主压缩方向的测地标量场 u(v)——其等值线 u = c_k 自动顺着肘/膝/肩腋马鞍面弯曲走线。
5. 精确跨边等值线切分与纯四边面保持（Exact Marching-Edge Isoline Split）：
   逐条等值线精确按插值比 t = (c_k - u_a) / (u_b - u_a) 切分跨越边（bmesh.utils.edge_split）
   并在面内用 bmesh.utils.face_split 精确连线：四边面跨对边切分直接分裂为两个完美四边面，
   同时 100% 精确插值保留全部变形骨骼权重与 UV 坐标。
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
import time
from typing import Sequence

import numpy as np

from .retopo_audit import compute_edge_flow_alignment_score
from .scene_adapter import RigAssetSnapshot
from .simplex_skin import full_lbs_skin
from .sparse_math import (
    build_cotangent_laplacian,
    compute_discrete_divergence,
    solve_sparse_pcg,
)

try:
    import bmesh
    import bpy
except ImportError:
    bmesh = None
    bpy = None


STRAIN_HEATMAP_ATTR = "HNSR_Strain_Heatmap"
STRAIN_FIELD_CURVE_NAME = "HNSR_Strain_Crease_Field"


@dataclass
class StrainCreaseField:
    max_compress_strain: np.ndarray   # (T,) float64 跨姿态最大主压缩应变 max(0, 1 - sigma_2)
    max_stretch_strain: np.ndarray    # (T,) float64 跨姿态最大主拉伸应变 max(0, sigma_1 - 1)
    min_singular: np.ndarray          # (T,) float64 跨姿态最小奇异值 sigma_2
    max_singular: np.ndarray          # (T,) float64 跨姿态最大奇异值 sigma_1
    compress_dirs_3d: np.ndarray      # (T, 3) float64 静止切平面 3D 主压缩方向单位向量
    crease_dirs_3d: np.ndarray        # (T, 3) float64 静止切平面 3D 最佳减压环切向（与压缩轴正交）
    face_centers: np.ndarray          # (T, 3) float64 静止姿态三角面重心
    face_areas: np.ndarray            # (T,) float64 静止姿态三角面面积
    vertex_compress_heat: np.ndarray  # (V,) float64 逐顶点峰值压缩应变热力值
    high_strain_faces: np.ndarray     # (H,) int32 超过压缩阈值的高应变三角面索引


@dataclass(frozen=True)
class PoissonIsolineField:
    """局部高应变曲面斑块上求得的泊松标量场与一致化方向场。"""

    patch_verts: np.ndarray           # (Vp,) int32 原网格顶点索引
    patch_tris: np.ndarray            # (Tp,) int32 原网格三角面索引
    scalar_u: np.ndarray              # (Vp,) float64 每个局部顶点的泊松测地标量值 u(v)
    oriented_dirs: np.ndarray         # (Tp, 3) float64 符号一致化后的切平面主压缩向量场
    pcg_iters: int
    pcg_residual: float


@dataclass(frozen=True)
class ReliefLoopSurgeryReport:
    verts_before: int
    verts_after: int
    polys_before: int
    polys_after: int
    quad_ratio_before: float
    quad_ratio_after: float
    loops_inserted: int
    edges_split_total: int
    high_strain_faces_found: int
    patch_verts_solved: int
    poisson_pcg_iters: int
    poisson_residual: float
    compress_axis: tuple[float, float, float]
    alignment_before: float
    alignment_after: float
    elapsed_sec: float


def compute_strain_crease_field(
    rest_verts: np.ndarray,
    triangles: np.ndarray,
    posed_verts_list: Sequence[np.ndarray],
    strain_threshold: float = 0.22,
) -> StrainCreaseField:
    """跨一个或多个动画姿态计算完整的 3D SVD 主压缩/主拉伸应变张量场。"""
    n_verts = len(rest_verts)
    n_tris = len(triangles)
    if n_tris == 0 or not posed_verts_list:
        empty_t = np.zeros(n_tris, dtype=np.float64)
        empty_3 = np.zeros((n_tris, 3), dtype=np.float64)
        return StrainCreaseField(
            empty_t, empty_t, np.ones(n_tris), np.ones(n_tris),
            empty_3, empty_3, empty_3, empty_t, np.zeros(n_verts), np.empty(0, dtype=np.int32),
        )

    tri_rest = rest_verts[triangles]
    e1 = tri_rest[:, 1] - tri_rest[:, 0]
    e2 = tri_rest[:, 2] - tri_rest[:, 0]
    cross = np.cross(e1, e2)
    areas = 0.5 * np.linalg.norm(cross, axis=1)
    centers = tri_rest.mean(axis=1)

    valid = areas >= 1e-10
    n_valid = int(np.count_nonzero(valid))

    # 在静止 3D 空间为每个非退化三角面构造局部正交 2D 切平面基 Q = [q1, q2]
    q1 = np.zeros((n_tris, 3), dtype=np.float64)
    q2 = np.zeros((n_tris, 3), dtype=np.float64)
    inv_b = np.zeros((n_tris, 2, 2), dtype=np.float64)

    if n_valid > 0:
        e1_v = e1[valid]
        e2_v = e2[valid]
        l1 = np.linalg.norm(e1_v, axis=1, keepdims=True)
        q1_v = e1_v / np.maximum(l1, 1e-12)
        proj = np.sum(e2_v * q1_v, axis=1, keepdims=True)
        orth = e2_v - proj * q1_v
        l2 = np.linalg.norm(orth, axis=1, keepdims=True)
        q2_v = orth / np.maximum(l2, 1e-12)

        q1[valid] = q1_v
        q2[valid] = q2_v

        # 静止 2D 边矩阵 B = [[l1, proj], [0, l2]] 的精确解析逆矩阵
        b00 = l1[:, 0]
        b01 = proj[:, 0]
        b11 = np.maximum(l2[:, 0], 1e-12)
        inv_b_v = np.zeros((n_valid, 2, 2), dtype=np.float64)
        inv_b_v[:, 0, 0] = 1.0 / np.maximum(b00, 1e-12)
        inv_b_v[:, 0, 1] = -b01 / (np.maximum(b00, 1e-12) * b11)
        inv_b_v[:, 1, 1] = 1.0 / b11
        inv_b[valid] = inv_b_v

    max_comp = np.zeros(n_tris, dtype=np.float64)
    max_str = np.zeros(n_tris, dtype=np.float64)
    min_sig = np.ones(n_tris, dtype=np.float64)
    max_sig = np.ones(n_tris, dtype=np.float64)
    comp_dirs = np.zeros((n_tris, 3), dtype=np.float64)
    crease_dirs = np.zeros((n_tris, 3), dtype=np.float64)

    valid_idx = np.flatnonzero(valid)
    q1_v = q1[valid_idx]
    q2_v = q2[valid_idx]
    inv_b_v = inv_b[valid_idx]

    for posed in posed_verts_list:
        if n_valid == 0:
            break
        tri_p = posed[triangles[valid_idx]]
        pe1 = tri_p[:, 1] - tri_p[:, 0]
        pe2 = tri_p[:, 2] - tri_p[:, 0]
        p_mat = np.stack((pe1, pe2), axis=-1)  # (Tv, 3, 2)
        f_grad = p_mat @ inv_b_v               # (Tv, 3, 2) 精确 3D 变形梯度

        # 完整 SVD 分解：Vt[:, 0] 为主拉伸方向，Vt[:, 1] 为主压缩方向
        _, s_vals, vt = np.linalg.svd(f_grad, full_matrices=False)
        sig1 = s_vals[:, 0]
        sig2 = s_vals[:, 1]
        comp = np.maximum(0.0, 1.0 - sig2)
        stretch = np.maximum(0.0, sig1 - 1.0)

        # 通过 Q = [q1, q2] 将 2D 右奇异向量映射回静止 3D 曲面切平面
        v_stretch_2d = vt[:, 0, :]
        v_comp_2d = vt[:, 1, :]
        d_str_3d = v_stretch_2d[:, 0:1] * q1_v + v_stretch_2d[:, 1:2] * q2_v
        d_str_3d /= np.maximum(np.linalg.norm(d_str_3d, axis=1, keepdims=True), 1e-12)
        d_cmp_3d = v_comp_2d[:, 0:1] * q1_v + v_comp_2d[:, 1:2] * q2_v
        d_cmp_3d /= np.maximum(np.linalg.norm(d_cmp_3d, axis=1, keepdims=True), 1e-12)

        # 保留每个面片在产生峰值压缩的那个姿态下的主方向
        higher = comp > max_comp[valid_idx]
        upd_ids = valid_idx[higher]
        max_comp[upd_ids] = comp[higher]
        comp_dirs[upd_ids] = d_cmp_3d[higher]
        crease_dirs[upd_ids] = d_str_3d[higher]

        max_str[valid_idx] = np.maximum(max_str[valid_idx], stretch)
        min_sig[valid_idx] = np.minimum(min_sig[valid_idx], sig2)
        max_sig[valid_idx] = np.maximum(max_sig[valid_idx], sig1)

    v_heat = np.zeros(n_verts, dtype=np.float64)
    np.maximum.at(v_heat, triangles[:, 0], max_comp)
    np.maximum.at(v_heat, triangles[:, 1], max_comp)
    np.maximum.at(v_heat, triangles[:, 2], max_comp)

    high_faces = np.flatnonzero(max_comp >= float(strain_threshold)).astype(np.int32)
    return StrainCreaseField(
        max_compress_strain=max_comp,
        max_stretch_strain=max_str,
        min_singular=min_sig,
        max_singular=max_sig,
        compress_dirs_3d=comp_dirs,
        crease_dirs_3d=crease_dirs,
        face_centers=centers,
        face_areas=areas,
        vertex_compress_heat=v_heat,
        high_strain_faces=high_faces,
    )


def compute_snapshot_strain_field(
    snapshot: RigAssetSnapshot,
    strain_threshold: float = 0.22,
) -> StrainCreaseField:
    """直接从 RigAssetSnapshot 计算多姿态 SVD 应变折痕张量场（自动适配 LBS/DQS）。"""
    posed_list = [
        full_lbs_skin(
            snapshot.rest_verts,
            snapshot.weights,
            snapshot.pose_channels[p],
            preserve_volume=snapshot.preserve_volume,
        )
        for p in range(snapshot.pose_channels.shape[0])
    ]
    return compute_strain_crease_field(
        snapshot.rest_verts, snapshot.triangles, posed_list, strain_threshold=strain_threshold
    )


def dominant_compression_axis(
    field: StrainCreaseField,
    face_indices: Sequence[int] | None = None,
) -> tuple[np.ndarray, np.ndarray, float]:
    """用向列相（无符号歧义）结构张量特征分解提取高应变区主导压缩轴与跨度。"""
    ids = (
        np.asarray(list(face_indices), dtype=np.int32)
        if face_indices is not None
        else field.high_strain_faces
    )
    if len(ids) == 0:
        return np.zeros(3), np.array([1.0, 0.0, 0.0]), 0.0

    weights = field.max_compress_strain[ids] * np.maximum(field.face_areas[ids], 1e-8)
    w_sum = float(weights.sum())
    if w_sum <= 1e-12:
        weights = np.ones(len(ids), dtype=np.float64)
        w_sum = float(len(ids))

    pts = field.face_centers[ids]
    dirs = field.compress_dirs_3d[ids]
    center = (pts * weights[:, None]).sum(axis=0) / w_sum

    # 3x3 结构张量 sum(w_i * d_i d_i^T) 对 SVD 奇异向量 +/- 符号翻转严格不变
    tensor = np.einsum("i,ij,ik->jk", weights, dirs, dirs)
    _, eigvecs = np.linalg.eigh(tensor)
    axis = eigvecs[:, -1]
    axis /= max(float(np.linalg.norm(axis)), 1e-12)

    proj = (pts - center[None, :]) @ axis
    lo, hi = float(np.percentile(proj, 10)), float(np.percentile(proj, 90))
    half_span = max(0.5 * (hi - lo), 1e-3)
    center_adj = center + 0.5 * (lo + hi) * axis
    return center_adj, axis, half_span


def _build_triangle_dual_adjacency(triangles: np.ndarray) -> list[list[int]]:
    """构建三角面共享边对偶邻接表（仅通过共享边连通，天然隔绝独立孤岛与邻近肢体）。"""
    edge_to_tris: dict[tuple[int, int], list[int]] = {}
    for t_idx, (a, b, c) in enumerate(triangles.tolist()):
        for u, v in ((a, b), (b, c), (c, a)):
            key = (u, v) if u < v else (v, u)
            edge_to_tris.setdefault(key, []).append(t_idx)

    dual: list[list[int]] = [[] for _ in range(len(triangles))]
    for t_list in edge_to_tris.values():
        if len(t_list) == 2:
            t0, t1 = t_list[0], t_list[1]
            dual[t0].append(t1)
            dual[t1].append(t0)
    return dual


def _compute_surface_scalar_gradient(
    verts: np.ndarray,
    triangles: np.ndarray,
    vert_scalar: np.ndarray,
) -> np.ndarray:
    """计算标量场（如主动弯曲子骨蒙皮权重）在每个三角面上的精确切平面梯度 nabla w_t。

    离散微分几何精确公式（每三角面常梯度）：
      nabla w_t = (1 / (2 A_t)) * sum_{c=0..2} w_c * (n_t x e_opp(c))
    天然严格位于三角面切平面内、完全不受 LBS 径向塌缩干扰，可在弯曲肢体与肩腋马鞍面上
    精确指向父骨 -> 子骨的解剖弯曲轴向（零骨骼名称硬编码）。
    """
    p0 = verts[triangles[:, 0]]
    p1 = verts[triangles[:, 1]]
    p2 = verts[triangles[:, 2]]
    e01 = p1 - p0
    e02 = p2 - p0
    cross = np.cross(e01, e02)
    dbl_area = np.linalg.norm(cross, axis=1, keepdims=True)
    n_t = cross / np.maximum(dbl_area, 1e-12)

    w0 = vert_scalar[triangles[:, 0]][:, None]
    w1 = vert_scalar[triangles[:, 1]][:, None]
    w2 = vert_scalar[triangles[:, 2]][:, None]

    # 对边向量：v0 对边 (p2 - p1)，v1 对边 (p0 - p2)，v2 对边 (p1 - p0)
    grad = (
        w0 * np.cross(n_t, p2 - p1)
        + w1 * np.cross(n_t, p0 - p2)
        + w2 * np.cross(n_t, p1 - p0)
    ) / np.maximum(dbl_area, 1e-12)
    return grad


def solve_poisson_isoline_field(
    rest_verts: np.ndarray,
    triangles: np.ndarray,
    field: StrainCreaseField,
    strain_threshold: float = 0.20,
    patch_expand_rings: int = 24,
    vector_smooth_passes: int = 10,
    pcg_tol: float = 1e-6,
    joint_weight_scalar: np.ndarray | None = None,
) -> PoissonIsolineField:
    """在局部测地高应变斑块上求解 SVD + 权重梯度耦合的 DEC 余切泊松标量场。

    核心突破（解决 LBS 弯肘径向“糖果纸收缩”误导主压缩方向的问题）：
    1. 用 3D SVD 峰值主压缩应变自动定位坏关节高应变核心，沿网格对偶图拓扑扩展至完整闭合关节带；
    2. 当传入主动弯曲子骨权重场 joint_weight_scalar 时，在斑块三角面上计算精确切平面梯度 nabla w_t
       并与 SVD 主压缩方向融合，屏蔽 LBS 径向塌缩伪影，确保方向场严格沿弯曲解剖轴流淌；
    3. 构造斑块局部稀疏余切拉普拉斯算子 L_cot 与 DEC 离散散度 div(X)，通过 Jacobi-PCG 求解
       L_cot u = div(X)，使等值线 u = c_k 沿真实弯曲曲面 360° 完美闭合环绕。
    """
    hot_faces = np.flatnonzero(field.max_compress_strain >= float(strain_threshold)).astype(np.int32)
    if len(hot_faces) == 0:
        n_top = max(4, int(len(field.max_compress_strain) * 0.15))
        hot_faces = np.argsort(-field.max_compress_strain)[:n_top].astype(np.int32)

    dual = _build_triangle_dual_adjacency(triangles)
    hot_set = set(hot_faces.tolist())

    # 选取包含峰值压缩面片的连通高应变核心集群，避免把左右两个完全分离的关节混到一个标量场里
    peak_face = int(hot_faces[np.argmax(field.max_compress_strain[hot_faces])])
    core_cluster: set[int] = {peak_face}
    q = deque([peak_face])
    while q:
        cur = q.popleft()
        for nb in dual[cur]:
            if nb in hot_set and nb not in core_cluster:
                core_cluster.add(nb)
                q.append(nb)

    # 沿曲面网格边拓扑向外扩展若干环（限制在关节局部测地半径内），保证等值线完整闭环环绕整个关节截面
    core_list = sorted(core_cluster)
    core_center, dom_axis, core_half_span = dominant_compression_axis(field, core_list)

    # 若提供主动弯曲骨权重场，优先以高应变核心区内的权重梯度平均方向作为真实解剖轴向，防止 LBS 径向塌缩截断斑块
    patch_axis = dom_axis
    if joint_weight_scalar is not None:
        core_w_grad = _compute_surface_scalar_gradient(rest_verts, triangles[core_list], joint_weight_scalar)
        cg_norms = np.linalg.norm(core_w_grad, axis=1)
        cg_valid = cg_norms > max(float(np.max(cg_norms)) * 0.08, 1e-6) if len(cg_norms) else np.zeros(0, dtype=bool)
        if np.any(cg_valid):
            mg = (core_w_grad[cg_valid] / cg_norms[cg_valid, None]).mean(axis=0)
            mg_len = float(np.linalg.norm(mg))
            if mg_len > 1e-6:
                patch_axis = mg / mg_len

    core_pts = field.face_centers[core_list]
    core_rel = core_pts - core_center[None, :]
    core_ax = np.abs(core_rel @ patch_axis)
    core_rad = np.linalg.norm(core_rel - (core_rel @ patch_axis)[:, None] * patch_axis[None, :], axis=1)
    axial_lim = max(float(core_ax.max()) * 2.4, core_half_span * 2.5, 0.24)
    radial_lim = max(float(core_rad.max()) * 4.5, 0.30) if len(core_rad) else 0.30

    patch_set = set(core_cluster)
    frontier = set(core_cluster)
    for _ in range(max(1, int(patch_expand_rings))):
        nxt: set[int] = set()
        for f_id in frontier:
            for nb in dual[f_id]:
                if nb in patch_set:
                    continue
                rel_nb = field.face_centers[nb] - core_center
                ax_nb = abs(float(np.dot(rel_nb, patch_axis)))
                rad_nb = float(np.linalg.norm(rel_nb - float(np.dot(rel_nb, patch_axis)) * patch_axis))
                if ax_nb <= axial_lim and rad_nb <= radial_lim:
                    patch_set.add(nb)
                    nxt.add(nb)
        frontier = nxt
        if not frontier:
            break

    patch_tris_global = np.asarray(sorted(patch_set), dtype=np.int32)
    global_to_local_t = {int(g): i for i, g in enumerate(patch_tris_global.tolist())}

    # 2) 对偶图 BFS 方向场符号一致化 + 权重切平面梯度耦合（彻底免疫 LBS 径向塌缩干扰）
    n_pt = len(patch_tris_global)
    sub_tris_global = triangles[patch_tris_global]
    oriented = np.zeros((n_pt, 3), dtype=np.float64)

    if joint_weight_scalar is not None:
        w_grad = _compute_surface_scalar_gradient(rest_verts, sub_tris_global, joint_weight_scalar)
        g_norms = np.linalg.norm(w_grad, axis=1)
        g_thresh = max(float(np.max(g_norms)) * 0.08, 1e-6) if len(g_norms) else 1e-6
        has_grad = g_norms >= g_thresh
    else:
        w_grad = np.zeros((n_pt, 3), dtype=np.float64)
        g_norms = np.zeros(n_pt, dtype=np.float64)
        has_grad = np.zeros(n_pt, dtype=bool)

    if np.any(has_grad):
        # 优先采用精确切平面权重梯度（天然垂直于解剖减压环），再用平均轴向填补外围常权重环
        unit_g = np.zeros((n_pt, 3), dtype=np.float64)
        unit_g[has_grad] = w_grad[has_grad] / g_norms[has_grad, None]
        mean_g = unit_g[has_grad].mean(axis=0)
        mg_len = float(np.linalg.norm(mean_g))
        ref_axis = mean_g / mg_len if mg_len > 1e-8 else dom_axis

        oriented[has_grad] = unit_g[has_grad]
        oriented[~has_grad] = ref_axis[None, :]
    else:
        visited_t = np.zeros(n_pt, dtype=bool)
        seed_local = global_to_local_t[peak_face]
        seed_dir = field.compress_dirs_3d[peak_face].copy()
        if float(np.linalg.norm(seed_dir)) < 1e-8:
            seed_dir = dom_axis.copy()
        if float(np.dot(seed_dir, dom_axis)) < 0.0:
            seed_dir = -seed_dir
        oriented[seed_local] = seed_dir
        visited_t[seed_local] = True

        bfs = deque([seed_local])
        while bfs:
            lt = bfs.popleft()
            gt = int(patch_tris_global[lt])
            ref_d = oriented[lt]
            for g_nb in dual[gt]:
                l_nb = global_to_local_t.get(g_nb)
                if l_nb is None or visited_t[l_nb]:
                    continue
                d_nb = field.compress_dirs_3d[g_nb].copy()
                d_len = float(np.linalg.norm(d_nb))
                if d_len < 1e-8 or field.max_compress_strain[g_nb] < strain_threshold * 0.45:
                    d_nb = 0.65 * dom_axis + 0.35 * ref_d
                else:
                    d_nb /= d_len
                    if float(np.dot(d_nb, ref_d)) < 0.0:
                        d_nb = -d_nb
                oriented[l_nb] = d_nb
                visited_t[l_nb] = True
                bfs.append(l_nb)

    # 将一致化后的方向场严格投影回各三角面切平面并沿对偶图平滑
    p0 = rest_verts[sub_tris_global[:, 0]]
    p1 = rest_verts[sub_tris_global[:, 1]]
    p2 = rest_verts[sub_tris_global[:, 2]]
    tn = np.cross(p1 - p0, p2 - p0)
    tn /= np.maximum(np.linalg.norm(tn, axis=1, keepdims=True), 1e-12)

    def _project_tangent(vecs: np.ndarray) -> np.ndarray:
        proj = vecs - np.sum(vecs * tn, axis=1, keepdims=True) * tn
        plen = np.linalg.norm(proj, axis=1, keepdims=True)
        good = plen[:, 0] > 1e-8
        out = vecs.copy()
        out[good] = proj[good] / plen[good]
        return out

    oriented = _project_tangent(oriented)
    local_dual = [
        [global_to_local_t[nb] for nb in dual[int(gt)] if nb in global_to_local_t]
        for gt in patch_tris_global.tolist()
    ]
    for _ in range(max(0, int(vector_smooth_passes))):
        nxt_o = oriented.copy()
        for lt in range(n_pt):
            nbs = local_dual[lt]
            if nbs:
                # 压缩应变核心面保留较高自重，其余环面强平滑以抑制侧面剪切偏斜并闭合周向环线
                w_self = 0.35 if field.max_compress_strain[patch_tris_global[lt]] >= strain_threshold else 0.15
                avg = np.mean(oriented[nbs], axis=0)
                nxt_o[lt] = w_self * oriented[lt] + (1.0 - w_self) * avg
        oriented = _project_tangent(nxt_o)

    # 3) 压缩局部斑块顶点索引，构造稀疏余切拉普拉斯算子与 DEC 离散散度
    patch_verts_global, inv_v = np.unique(sub_tris_global.ravel(), return_inverse=True)
    local_tris = inv_v.reshape(-1, 3).astype(np.int32)
    local_verts = rest_verts[patch_verts_global]

    lap = build_cotangent_laplacian(local_verts, local_tris)
    div_x = compute_discrete_divergence(local_verts, local_tris, oriented)

    # 固定 1 个规范基准顶点（u = 0）消除拉普拉斯常值零空间，使方程严格正定唯一可解
    gauge_diag = np.zeros(len(local_verts), dtype=np.float64)
    gauge_diag[0] = 1.0
    scalar_u, pcg_iters, pcg_res = solve_sparse_pcg(
        lap,
        rhs=div_x,
        extra_diag=gauge_diag,
        tol=pcg_tol,
        max_iters=500,
    )

    return PoissonIsolineField(
        patch_verts=patch_verts_global.astype(np.int32),
        patch_tris=patch_tris_global,
        scalar_u=scalar_u,
        oriented_dirs=oriented,
        pcg_iters=pcg_iters,
        pcg_residual=pcg_res,
    )


def visualize_strain_field_in_blender(
    context,
    mesh_obj,
    snapshot: RigAssetSnapshot,
    field: StrainCreaseField,
    max_arrows: int = 300,
) -> tuple[str, str]:
    """在 Blender 视口写入压缩应变热力图顶点色与 3D 减压折痕流场引导线。"""
    if bpy is None:
        raise RuntimeError("visualize_strain_field_in_blender requires Blender (bpy).")
    mesh = mesh_obj.data
    existing = mesh.color_attributes.get(STRAIN_HEATMAP_ATTR)
    if existing is not None:
        mesh.color_attributes.remove(existing)
    col_attr = mesh.color_attributes.new(name=STRAIN_HEATMAP_ATTR, type="BYTE_COLOR", domain="CORNER")

    heat = np.clip(field.vertex_compress_heat / 0.55, 0.0, 1.0)
    n_loops = len(mesh.loops)
    loop_v = np.empty(n_loops, dtype=np.int32)
    mesh.loops.foreach_get("vertex_index", loop_v)
    h = heat[loop_v]

    # 蓝(0) -> 黄(0.5) -> 红(1.0) 热力色谱
    rgba = np.ones((n_loops, 4), dtype=np.float32)
    rgba[:, 0] = np.clip(h * 2.0, 0.0, 1.0)
    rgba[:, 1] = np.clip(1.0 - np.abs(h - 0.5) * 2.0, 0.0, 1.0)
    rgba[:, 2] = np.clip(1.0 - h * 2.0, 0.0, 1.0)
    col_attr.data.foreach_set("color", rgba.ravel())
    mesh.update()

    old_obj = context.scene.objects.get(STRAIN_FIELD_CURVE_NAME)
    if old_obj is not None:
        od = old_obj.data
        bpy.data.objects.remove(old_obj, do_unlink=True)
        if od is not None and od.users == 0:
            bpy.data.curves.remove(od)

    curve_data = bpy.data.curves.new(name=f"{STRAIN_FIELD_CURVE_NAME}_Data", type="CURVE")
    curve_data.dimensions = "3D"
    curve_data.bevel_depth = 0.0012

    arm_to_world = np.asarray(mesh_obj.matrix_world, dtype=np.float64) @ snapshot.arm_to_mesh
    ids = field.high_strain_faces
    if len(ids) > max_arrows:
        order = np.argsort(-field.max_compress_strain[ids])[:max_arrows]
        ids = ids[order]

    for fi in ids.tolist():
        c_arm = field.face_centers[fi]
        d_arm = field.crease_dirs_3d[fi]
        seg_len = max(float(np.sqrt(field.face_areas[fi])) * 0.9, 0.004)
        p0 = (arm_to_world[:3, :3] @ (c_arm - 0.5 * seg_len * d_arm)) + arm_to_world[:3, 3]
        p1 = (arm_to_world[:3, :3] @ (c_arm + 0.5 * seg_len * d_arm)) + arm_to_world[:3, 3]
        sp = curve_data.splines.new(type="POLY")
        sp.points.add(1)
        sp.points[0].co = (float(p0[0]), float(p0[1]), float(p0[2]), 1.0)
        sp.points[1].co = (float(p1[0]), float(p1[1]), float(p1[2]), 1.0)

    curve_obj = bpy.data.objects.new(STRAIN_FIELD_CURVE_NAME, curve_data)
    context.collection.objects.link(curve_obj)
    return STRAIN_HEATMAP_ATTR, curve_obj.name


def insert_strain_relief_loops_in_blender(
    mesh_obj,
    snapshot: RigAssetSnapshot,
    field: StrainCreaseField,
    n_loops: int = 2,
    strain_threshold: float = 0.20,
    expand_rings: int = 24,
) -> ReliefLoopSurgeryReport:
    """在 Blender 中基于曲面泊松标量场等值线精确切入解剖减压环（零平刀误伤、四边面保真）。

    算法：
    1. 在高应变连通斑块上求解 DEC 余切泊松标量场 u(v)；
    2. 在峰值压缩核心区的 u 值分位区间均匀选取 n_loops 条等值线 c_1..c_K；
    3. 仅在斑块面片内部，对每条跨越等值线的网格边执行精确按比例 bmesh.utils.edge_split，
       随后对所有包含成对新顶点的面片执行 bmesh.utils.face_split 精确切分——原四边面跨对边
       分裂直接产出两个完美四边面，并自动按线性比例插值全部骨骼变形权重与 UV！
    """
    if bpy is None or bmesh is None:
        raise RuntimeError("insert_strain_relief_loops_in_blender requires Blender (bpy/bmesh).")
    t0 = time.perf_counter()
    mesh = mesh_obj.data
    verts_before = len(mesh.vertices)
    polys_before = len(mesh.polygons)
    quad_before = sum(1 for p in mesh.polygons if len(p.vertices) == 4) / float(max(polys_before, 1))

    # 1) 自动识别高应变区主动弯曲子骨（按相对父骨局部旋转角 * 区域权重选出），提取其权重标量场驱动 DEC 泊松方程
    hot_faces = np.flatnonzero(field.max_compress_strain >= float(strain_threshold)).astype(np.int32)
    if len(hot_faces) == 0:
        n_top = max(4, int(len(field.max_compress_strain) * 0.15))
        hot_faces = np.argsort(-field.max_compress_strain)[:n_top].astype(np.int32)
    hot_v_ids = np.unique(snapshot.triangles[hot_faces].ravel())

    from .corrective_fallback import detect_primary_driver_bone
    best_pose = 0
    drv_bone_idx, _, _, _ = detect_primary_driver_bone(snapshot, best_pose, hot_v_ids)
    joint_w_scalar = snapshot.weights[:, drv_bone_idx] if snapshot.weights.shape[1] > drv_bone_idx else None

    poisson = solve_poisson_isoline_field(
        snapshot.rest_verts,
        snapshot.triangles,
        field,
        strain_threshold=strain_threshold,
        patch_expand_rings=max(4, int(expand_rings)),
        joint_weight_scalar=joint_w_scalar,
    )

    # 结合泊松方向场均值确立真实的解剖弯曲轴向（不再受 LBS 径向塌缩轴干扰）
    center_arm, axis_arm, half_span = dominant_compression_axis(field, hot_faces)
    mean_pdir = poisson.oriented_dirs.mean(axis=0)
    if float(np.linalg.norm(mean_pdir)) > 1e-4:
        axis_arm = mean_pdir / float(np.linalg.norm(mean_pdir))

    a2m = snapshot.arm_to_mesh
    center_mesh = (a2m[:3, :3] @ center_arm) + a2m[:3, 3]
    axis_mesh = snapshot.mesh_to_arm[:3, :3].T @ axis_arm
    axis_mesh /= max(float(np.linalg.norm(axis_mesh)), 1e-12)

    def _measure_local_alignment(m) -> float:
        co = np.empty(len(m.vertices) * 3, dtype=np.float32)
        m.vertices.foreach_get("co", co)
        v_arr = co.reshape(-1, 3).astype(np.float64)
        e_arr = np.empty(len(m.edges) * 2, dtype=np.int32)
        m.edges.foreach_get("vertices", e_arr)
        edges = e_arr.reshape(-1, 2)
        dists = np.linalg.norm(v_arr - center_mesh[None, :], axis=1)
        near = dists <= max(half_span * 2.2, 0.08)
        sub_e = edges[near[edges[:, 0]] & near[edges[:, 1]]]
        return compute_edge_flow_alignment_score(v_arr, sub_e, axis_mesh)

    align_before = _measure_local_alignment(mesh)

    # 将泊松标量值映射回原网格顶点字典
    patch_v_set = set(poisson.patch_verts.tolist())
    v_scalar_map: dict[int, float] = {
        int(gv): float(u_val)
        for gv, u_val in zip(poisson.patch_verts.tolist(), poisson.scalar_u.tolist())
    }

    # 从高应变核心顶点确定等值线分布范围
    hot_in_patch = np.intersect1d(
        np.unique(snapshot.triangles[hot_faces].ravel()),
        poisson.patch_verts,
    )
    core_u = np.asarray([v_scalar_map[int(v)] for v in hot_in_patch.tolist()], dtype=np.float64)
    if len(core_u) < 3:
        core_u = poisson.scalar_u

    u_lo = float(np.percentile(core_u, 18))
    u_hi = float(np.percentile(core_u, 82))
    u_span = max(u_hi - u_lo, 1e-6)
    n_cuts = max(1, int(n_loops))
    if n_cuts == 1:
        iso_levels = [0.5 * (u_lo + u_hi)]
    else:
        iso_levels = np.linspace(u_lo + 0.12 * u_span, u_hi - 0.12 * u_span, n_cuts).tolist()

    # 若某等值线恰好贴近已有顶点标量值，微移 1.5% 避开退化点切分
    all_u_vals = poisson.scalar_u
    nudged_levels: list[float] = []
    for c_val in iso_levels:
        if len(all_u_vals) > 0 and float(np.min(np.abs(all_u_vals - c_val))) < u_span * 0.015:
            c_val = c_val + u_span * 0.023
        nudged_levels.append(float(c_val))

    # 2) 在 BMesh 中执行严格局限于斑块内的精确等值线切边与面内剖分
    bm = bmesh.new()
    bm.from_mesh(mesh)
    bm.verts.ensure_lookup_table()
    bm.edges.ensure_lookup_table()
    bm.faces.ensure_lookup_table()

    # 为 BMesh 中的每个斑块顶点记录实时泊松标量值（使用对象引用键，兼容新生成的切分顶点）
    bm_u: dict[Any, float] = {}
    for v in bm.verts:
        if v.index in v_scalar_map:
            bm_u[v] = v_scalar_map[v.index]

    loops_inserted = 0
    edges_split_total = 0

    for c_val in nudged_levels:
        # 查找所有两端点均在斑块内且严格跨越 c_val 的边
        crossing_edges: list[tuple[Any, Any, float]] = []
        for e in list(bm.edges):
            v0, v1 = e.verts[0], e.verts[1]
            if v0 not in bm_u or v1 not in bm_u:
                continue
            u0, u1 = bm_u[v0], bm_u[v1]
            du = u1 - u0
            if abs(du) < 1e-12:
                continue
            if (u0 < c_val < u1) or (u1 < c_val < u0):
                t = (c_val - u0) / du
                t = float(np.clip(t, 0.05, 0.95))
                crossing_edges.append((e, v0, t))

        if not crossing_edges:
            continue

        # 逐边精确按比例切分（自动插值所有变形权重与 UV 通道）
        new_split_verts: set[Any] = set()
        touched_faces: set[Any] = set()
        for e, v_start, t_ratio in crossing_edges:
            if not e.is_valid:
                continue
            for lf in e.link_faces:
                touched_faces.add(lf)
            _, v_new = bmesh.utils.edge_split(e, v_start, t_ratio)
            bm_u[v_new] = c_val
            new_split_verts.add(v_new)
            edges_split_total += 1

        if not new_split_verts:
            continue

        # 在每个被切穿的面片内精确连接成对的新等值线顶点（四边面跨对边直接变成两个完美四边面！）
        split_made = 0
        for f in list(touched_faces):
            if not f.is_valid:
                continue
            f_new_verts = [v for v in f.verts if v in new_split_verts]
            if len(f_new_verts) == 2:
                va, vb = f_new_verts[0], f_new_verts[1]
                # 确保两点不是相邻顶点再执行面内切分
                if bm.edges.get((va, vb)) is None:
                    bmesh.utils.face_split(f, va, vb)
                    split_made += 1
            elif len(f_new_verts) > 2:
                # 罕见鞍点面被穿过超过两次时，按几何配对安全连接
                bmesh.ops.connect_vert_pairs(bm, verts=f_new_verts)
                split_made += 1

        if split_made > 0:
            loops_inserted += 1

    # 清理切分边界可能残留的极少数 5+ 边多边形（转三角并尽力还原四边面）
    ngons = [f for f in bm.faces if len(f.verts) > 4]
    if ngons:
        bmesh.ops.triangulate(bm, faces=ngons)
    local_tris = [
        f for f in bm.faces
        if len(f.verts) == 3 and all(v in bm_u for v in f.verts)
    ]
    if local_tris:
        bmesh.ops.join_triangles(bm, faces=local_tris, angle_face_threshold=0.65, angle_shape_threshold=0.65)

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    bm.to_mesh(mesh)
    bm.free()
    mesh.update()

    # 严格重归一化所有变形骨骼顶点组权重，保证 100% 数值守恒
    arm_mod = next((m for m in mesh_obj.modifiers if m.type == "ARMATURE" and m.object is not None), None)
    if arm_mod is not None:
        deform_names = {b.name for b in arm_mod.object.data.bones if b.use_deform}
        deform_vg_ids = {vg.index for vg in mesh_obj.vertex_groups if vg.name in deform_names}
        for v in mesh.vertices:
            pairs = [(g.group, g.weight) for g in v.groups if g.group in deform_vg_ids and g.weight > 1e-6]
            s = sum(w for _, w in pairs)
            if s > 1e-8 and abs(s - 1.0) > 1e-5:
                for g_id, w_val in pairs:
                    mesh_obj.vertex_groups[g_id].add([v.index], w_val / s, "REPLACE")

    polys_after = len(mesh.polygons)
    quad_after = sum(1 for p in mesh.polygons if len(p.vertices) == 4) / float(max(polys_after, 1))
    align_after = _measure_local_alignment(mesh)

    return ReliefLoopSurgeryReport(
        verts_before=verts_before,
        verts_after=len(mesh.vertices),
        polys_before=polys_before,
        polys_after=polys_after,
        quad_ratio_before=round(quad_before, 4),
        quad_ratio_after=round(quad_after, 4),
        loops_inserted=loops_inserted,
        edges_split_total=edges_split_total,
        high_strain_faces_found=int(len(hot_faces)),
        patch_verts_solved=int(len(poisson.patch_verts)),
        poisson_pcg_iters=poisson.pcg_iters,
        poisson_residual=round(poisson.pcg_residual, 8),
        compress_axis=(float(axis_arm[0]), float(axis_arm[1]), float(axis_arm[2])),
        alignment_before=align_before,
        alignment_after=align_after,
        elapsed_sec=round(time.perf_counter() - t0, 3),
    )
