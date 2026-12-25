"""离散微分几何与稀疏线性求解内核（纯 NumPy，零 SciPy 依赖，兼容 Blender 4.2+/5.x）。

提供所有高阶几何求解器共用的数学基础设施：
1. 三角网格余切权重拉普拉斯算子（Cotangent-Weighted Discrete Laplace-Beltrami Operator，
   Pinkall & Polthier 1993），以稀疏边表（COO/对称边对）形式表示，支持上万顶点网格。
2. 向量化 Jacobi 预处理共轭梯度稀疏求解器（Jacobi-PCG），支持多右端项（如 XYZ 三通道）
   同时收敛，避免构建 O(V^2) 稠密矩阵。
3. 网格局部切向量场的离散散度算子（Discrete Exterior Calculus Divergence），用于泊松标量场求解。
4. Umeyama (1991) 闭式加权相似变换对齐（最优缩放 s、正交旋转 R 与平移 t）。
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class SparseCotangentLaplacian:
    """稀疏对称半正定余切拉普拉斯算子（无稠密 V x V 矩阵分配）。

    矩阵定义为：
      (L x)_i = sum_{j in N(i)} w_ij * (x_i - x_j)
    其中每条无向边 (u, v) 带有严格正权重 w_uv > 0（由相邻两三角形对角余切之和的 1/2
    经安全正下界钳位得到，确保刚度矩阵绝对对称半正定、共轭梯度必然收敛）。
    """

    n_verts: int
    edge_u: np.ndarray     # (E,) int32 无向边端点 u（u < v）
    edge_v: np.ndarray     # (E,) int32 无向边端点 v（u < v）
    edge_w: np.ndarray     # (E,) float64 正余切边权 w_uv
    diag: np.ndarray       # (V,) float64 对角元素 sum_{j in N(i)} w_ij
    vert_areas: np.ndarray # (V,) float64 顶点混合重心质量面积（Barycentric Area）

    def matvec(self, x: np.ndarray, extra_diag: np.ndarray | None = None) -> np.ndarray:
        """计算 (L + diag(extra_diag)) @ x，支持 1D (V,) 与 2D (V, C) 输入。"""
        arr = np.asarray(x, dtype=np.float64)
        is_1d = arr.ndim == 1
        if is_1d:
            arr = arr[:, None]

        diff = (arr[self.edge_u] - arr[self.edge_v]) * self.edge_w[:, None]
        out = np.zeros_like(arr)
        np.add.at(out, self.edge_u, diff)
        np.add.at(out, self.edge_v, -diff)

        if extra_diag is not None:
            out += np.asarray(extra_diag, dtype=np.float64)[:, None] * arr

        return out[:, 0] if is_1d else out


def triangulate_polygons(polygons: list[list[int]] | np.ndarray) -> np.ndarray:
    """将任意多边形列表（三边/四边/N边形）扇形三角化为 (T, 3) int32 索引数组。"""
    if isinstance(polygons, np.ndarray) and polygons.ndim == 2 and polygons.shape[1] == 3:
        return np.ascontiguousarray(polygons, dtype=np.int32)
    tris: list[tuple[int, int, int]] = []
    for poly in polygons:
        m = len(poly)
        if m == 3:
            tris.append((int(poly[0]), int(poly[1]), int(poly[2])))
        elif m == 4:
            a, b, c, d = int(poly[0]), int(poly[1]), int(poly[2]), int(poly[3])
            tris.append((a, b, c))
            tris.append((a, c, d))
        elif m > 4:
            v0 = int(poly[0])
            for k in range(1, m - 1):
                tris.append((v0, int(poly[k]), int(poly[k + 1])))
    if not tris:
        return np.empty((0, 3), dtype=np.int32)
    return np.asarray(tris, dtype=np.int32)


def _triangle_cotangents(p0: np.ndarray, p1: np.ndarray, p2: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """向量化计算每个三角形三个顶点处的余切值 (cot0, cot1, cot2) 与面积。"""
    e01 = p1 - p0
    e02 = p2 - p0
    e12 = p2 - p1

    cross = np.cross(e01, e02)
    dbl_area = np.linalg.norm(cross, axis=1)
    safe_dbl = np.maximum(dbl_area, 1e-12)

    # cos(theta_i) / sin(theta_i) = dot(u, v) / ||u x v||
    cot0 = np.sum(e01 * e02, axis=1) / safe_dbl
    cot1 = np.sum((-e01) * e12, axis=1) / safe_dbl
    cot2 = np.sum((-e02) * (-e12), axis=1) / safe_dbl

    # 对极钝角（> 165°）或退化狭长三角面做稳健钳位，确保余切权重数值稳定
    cot0 = np.clip(cot0, -4.0, 20.0)
    cot1 = np.clip(cot1, -4.0, 20.0)
    cot2 = np.clip(cot2, -4.0, 20.0)
    return cot0, cot1, cot2, 0.5 * dbl_area


def build_cotangent_laplacian(
    verts: np.ndarray,
    triangles: np.ndarray,
    min_edge_weight: float = 1e-3,
) -> SparseCotangentLaplacian:
    """构建三角网格的稀疏余切拉普拉斯算子。

    对于每条边 (i, j)，累加相邻三角面对角余切的 0.5 倍：
      w_ij = 0.5 * (cot alpha_ij + cot beta_ij)
    并施加正下界 min_edge_weight（处理野生网格里的极端钝角），确保刚度矩阵严格半正定。
    """
    v_arr = np.asarray(verts, dtype=np.float64)
    tris = np.asarray(triangles, dtype=np.int32)
    n_verts = len(v_arr)
    if n_verts == 0 or len(tris) == 0:
        return SparseCotangentLaplacian(
            n_verts=n_verts,
            edge_u=np.empty(0, dtype=np.int32),
            edge_v=np.empty(0, dtype=np.int32),
            edge_w=np.empty(0, dtype=np.float64),
            diag=np.zeros(n_verts, dtype=np.float64),
            vert_areas=np.zeros(n_verts, dtype=np.float64),
        )

    i0, i1, i2 = tris[:, 0], tris[:, 1], tris[:, 2]
    cot0, cot1, cot2, areas = _triangle_cotangents(v_arr[i0], v_arr[i1], v_arr[i2])

    # 累加重心质量面积：每个三角形的 1/3 面积分配给 3 个顶点
    vert_areas = np.zeros(n_verts, dtype=np.float64)
    third_area = areas / 3.0
    np.add.at(vert_areas, i0, third_area)
    np.add.at(vert_areas, i1, third_area)
    np.add.at(vert_areas, i2, third_area)

    # 三条边与其对角余切配对：(i1,i2)->cot0, (i2,i0)->cot1, (i0,i1)->cot2
    raw_u = np.concatenate([i1, i2, i0])
    raw_v = np.concatenate([i2, i0, i1])
    raw_w = 0.5 * np.concatenate([cot0, cot1, cot2])

    # 规范化为无向边 (min, max) 并合并同一条边来自两个邻面的余切权重
    u_min = np.minimum(raw_u, raw_v).astype(np.int64)
    v_max = np.maximum(raw_u, raw_v).astype(np.int64)
    edge_keys = u_min * np.int64(n_verts) + v_max

    uniq_keys, inv = np.unique(edge_keys, return_inverse=True)
    edge_w = np.zeros(len(uniq_keys), dtype=np.float64)
    np.add.at(edge_w, inv, raw_w)
    edge_w = np.maximum(edge_w, float(min_edge_weight))

    edge_u = (uniq_keys // np.int64(n_verts)).astype(np.int32)
    edge_v = (uniq_keys % np.int64(n_verts)).astype(np.int32)

    diag = np.zeros(n_verts, dtype=np.float64)
    np.add.at(diag, edge_u, edge_w)
    np.add.at(diag, edge_v, edge_w)

    return SparseCotangentLaplacian(
        n_verts=n_verts,
        edge_u=edge_u,
        edge_v=edge_v,
        edge_w=edge_w,
        diag=diag,
        vert_areas=vert_areas,
    )


def solve_sparse_pcg(
    lap: SparseCotangentLaplacian,
    rhs: np.ndarray,
    extra_diag: np.ndarray | None = None,
    x0: np.ndarray | None = None,
    tol: float = 1e-6,
    max_iters: int = 400,
    ridge: float = 1e-9,
) -> tuple[np.ndarray, int, float]:
    """向量化 Jacobi 预处理共轭梯度法（PCG）求解对称正定稀疏线性系统。

    求解：(L + diag(extra_diag + ridge)) X = rhs
    支持 1D 标量场 rhs (V,) 或多列向量场 rhs (V, C)（如 3D 坐标同步求解）。
    返回 (解矩阵 X, 实际迭代步数, 最终相对残差)。
    """
    b = np.asarray(rhs, dtype=np.float64)
    is_1d = b.ndim == 1
    if is_1d:
        b = b[:, None]

    n_verts, n_cols = b.shape
    if n_verts == 0:
        return (b[:, 0] if is_1d else b.copy()), 0, 0.0

    d_extra = np.full(n_verts, float(ridge), dtype=np.float64)
    if extra_diag is not None:
        d_extra = d_extra + np.asarray(extra_diag, dtype=np.float64)

    total_diag = np.maximum(lap.diag + d_extra, 1e-12)
    inv_m = (1.0 / total_diag)[:, None]  # Jacobi 对角预条件器 M^{-1}

    x = np.zeros_like(b) if x0 is None else np.asarray(x0, dtype=np.float64).reshape(n_verts, n_cols).copy()

    # 初始残差 r = b - A x
    r = b - lap.matvec(x, extra_diag=d_extra)
    b_norm = float(np.linalg.norm(b))
    if b_norm <= 1e-15:
        return (x[:, 0] if is_1d else x), 0, 0.0

    z = inv_m * r
    p = z.copy()
    rz_old = np.sum(r * z, axis=0)  # 每列独立内积 (C,)

    rel_res = float(np.linalg.norm(r)) / b_norm
    if rel_res <= tol:
        return (x[:, 0] if is_1d else x), 0, rel_res

    iters_used = 0
    for it in range(1, max(1, int(max_iters)) + 1):
        iters_used = it
        ap = lap.matvec(p, extra_diag=d_extra)
        pap = np.sum(p * ap, axis=0)
        safe_pap = np.where(np.abs(pap) > 1e-30, pap, 1.0)
        alpha = np.where(np.abs(pap) > 1e-30, rz_old / safe_pap, 0.0)

        x += p * alpha[None, :]
        r -= ap * alpha[None, :]

        rel_res = float(np.linalg.norm(r)) / b_norm
        if rel_res <= tol:
            break

        z = inv_m * r
        rz_new = np.sum(r * z, axis=0)
        safe_old = np.where(np.abs(rz_old) > 1e-30, rz_old, 1.0)
        beta = np.where(np.abs(rz_old) > 1e-30, rz_new / safe_old, 0.0)
        p = z + p * beta[None, :]
        rz_old = rz_new

    return (x[:, 0] if is_1d else x), iters_used, rel_res


def compute_discrete_divergence(
    verts: np.ndarray,
    triangles: np.ndarray,
    face_vectors: np.ndarray,
) -> np.ndarray:
    """计算三角网格切面向量场 X_t 的离散外微分（DEC）顶点散度 div(X)_i。

    严格公式（Crane et al., Geodesics in Heat, 2013）：
      div(X)_i = 0.5 * sum_{t = (i, j, k)} [ cot(theta_k) * ((p_j - p_i) . X_t)
                                           + cot(theta_j) * ((p_k - p_i) . X_t) ]
    用于求解泊松标量场 L u = div(X)，使标量场梯度 nabla u 在最小二乘意义下最佳贴合目标向量场 X。
    """
    v_arr = np.asarray(verts, dtype=np.float64)
    tris = np.asarray(triangles, dtype=np.int32)
    vec = np.asarray(face_vectors, dtype=np.float64)
    n_verts = len(v_arr)
    div = np.zeros(n_verts, dtype=np.float64)
    if n_verts == 0 or len(tris) == 0:
        return div

    i0, i1, i2 = tris[:, 0], tris[:, 1], tris[:, 2]
    p0, p1, p2 = v_arr[i0], v_arr[i1], v_arr[i2]
    cot0, cot1, cot2, _ = _triangle_cotangents(p0, p1, p2)

    # 顶点 0 的两条出边：(p1 - p0) 对应对角 theta_2，(p2 - p0) 对应对角 theta_1
    e01 = p1 - p0
    e02 = p2 - p0
    e12 = p2 - p1

    d01 = np.sum(e01 * vec, axis=1)
    d02 = np.sum(e02 * vec, axis=1)
    d12 = np.sum(e12 * vec, axis=1)

    c0 = 0.5 * (cot2 * d01 + cot1 * d02)
    c1 = 0.5 * (cot2 * (-d01) + cot0 * d12)
    c2 = 0.5 * (cot1 * (-d02) + cot0 * (-d12))

    np.add.at(div, i0, c0)
    np.add.at(div, i1, c1)
    np.add.at(div, i2, c2)
    return div


def umeyama_similarity_alignment(
    src_points: np.ndarray,
    dst_points: np.ndarray,
    weights: np.ndarray | None = None,
    allow_scale: bool = True,
) -> tuple[float, np.ndarray, np.ndarray]:
    """Umeyama (1991) 闭式加权相似变换求解：min sum_i w_i || s R x_i + t - y_i ||^2。

    返回 (最优正缩放 s, 严格右手正交旋转矩阵 R (3,3), 平移向量 t (3,))。
    """
    src = np.asarray(src_points, dtype=np.float64)
    dst = np.asarray(dst_points, dtype=np.float64)
    n = len(src)
    if n == 0:
        return 1.0, np.eye(3, dtype=np.float64), np.zeros(3, dtype=np.float64)

    if weights is None:
        w = np.full(n, 1.0 / float(n), dtype=np.float64)
    else:
        w = np.maximum(np.asarray(weights, dtype=np.float64), 0.0)
        ws = float(w.sum())
        w = w / ws if ws > 1e-12 else np.full(n, 1.0 / float(n), dtype=np.float64)

    mu_x = np.sum(src * w[:, None], axis=0)
    mu_y = np.sum(dst * w[:, None], axis=0)
    xc = src - mu_x[None, :]
    yc = dst - mu_y[None, :]

    var_x = float(np.sum(w * np.sum(xc * xc, axis=1)))
    if var_x <= 1e-12:
        return 1.0, np.eye(3, dtype=np.float64), mu_y - mu_x

    # 协方差矩阵 Sigma_xy = sum_i w_i * yc_i * xc_i^T
    cov = (yc * w[:, None]).T @ xc
    u, s_vals, vt = np.linalg.svd(cov)
    d = np.ones(3, dtype=np.float64)
    if np.linalg.det(u) * np.linalg.det(vt) < 0.0:
        d[2] = -1.0

    rot = u @ np.diag(d) @ vt
    scale = float(np.sum(s_vals * d) / var_x) if allow_scale else 1.0
    scale = max(scale, 1e-4)
    trans = mu_y - scale * (rot @ mu_x)
    return scale, rot, trans
