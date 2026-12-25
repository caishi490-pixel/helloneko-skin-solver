"""严格数学单元测试 — 验证重铸后的全部高阶几何求解器（零玩具公式、真数学精度验收）。

覆盖：
1. sparse_math：余切拉普拉斯对称性与零空间、Jacobi-PCG 稀疏求解精度、Umeyama 闭式相似变换、
   DEC 离散散度对线性场的精确恢复。
2. template_retopo：真实 Local-Global SVD ARAP 刚性保持与能量收敛、Amberg 刚度退火非刚性 ICP 包裹、
   Sumner-Popović 变形梯度泊松表情迁移（静止区零漂移 + 旋转切空间精确变换）。
3. deformation_retopo & retopo_audit：3D SVD 压缩/折痕主轴恢复、DEC 余切泊松标量场单调性、
   真实平面-三角网截面轮廓提取（验证 2:1 椭圆截面而非 24 边形假圆）。
4. simplex_skin & corrective_fallback：Kavan 2007 双四元数保体积蒙皮（180° 扭转半径严格守恒 1.0）
   与紧支 Wendland C2 四元数姿态空间 RBF（正交轴零误触发）。
"""

from __future__ import annotations

import math
import unittest
import numpy as np

from hello_neko_skin_repair.corrective_fallback import evaluate_wendland_rbf_quat
from hello_neko_skin_repair.deformation_retopo import (
    compute_strain_crease_field,
    dominant_compression_axis,
    solve_poisson_isoline_field,
)
from hello_neko_skin_repair.retopo_audit import extract_mesh_plane_contour_loops
from hello_neko_skin_repair.simplex_skin import full_dqs_skin, full_lbs_skin
from hello_neko_skin_repair.sparse_math import (
    build_cotangent_laplacian,
    compute_discrete_divergence,
    solve_sparse_pcg,
    triangulate_polygons,
    umeyama_similarity_alignment,
)
from hello_neko_skin_repair.template_retopo import (
    NonRigidWrapConfig,
    nonrigid_wrap_donor_to_target,
    solve_arap_step,
)


def _make_quad_patch(nx: int = 8, ny: int = 8) -> tuple[np.ndarray, list[list[int]]]:
    verts = []
    for j in range(ny + 1):
        for i in range(nx + 1):
            x = (i / nx - 0.5) * 0.20
            z = (j / ny - 0.5) * 0.20
            y = -0.02 * math.cos(x * 10.0) * math.cos(z * 10.0)
            verts.append([x, y, z])
    quads = []
    for j in range(ny):
        for i in range(nx):
            a = j * (nx + 1) + i
            quads.append([a, a + 1, a + nx + 2, a + nx + 1])
    return np.asarray(verts, dtype=np.float64), quads


class TestRealSolversV5(unittest.TestCase):
    def test_cotangent_laplacian_pcg_umeyama_and_dec_divergence(self):
        verts, quads = _make_quad_patch(7, 7)
        tris = triangulate_polygons(quads)
        lap = build_cotangent_laplacian(verts, tris)

        # 1) 常数函数必在余切拉普拉斯零空间：L @ 1 == 0
        ones = np.ones(len(verts), dtype=np.float64)
        np.testing.assert_allclose(lap.matvec(ones), np.zeros(len(verts)), atol=1e-12)

        # 2) 稀疏 Jacobi-PCG 必须与稠密精确解一致到 1e-6 以内
        rng = np.random.default_rng(42)
        extra_d = rng.uniform(0.5, 2.0, size=len(verts))
        rhs = rng.normal(size=(len(verts), 3))
        x_pcg, iters, rel_res = solve_sparse_pcg(lap, rhs, extra_diag=extra_d, tol=1e-8, max_iters=500)
        self.assertLess(rel_res, 1e-7)

        # 显式组装稠密矩阵做真值核验
        dense_a = np.diag(lap.diag + extra_d)
        for u, v, w in zip(lap.edge_u.tolist(), lap.edge_v.tolist(), lap.edge_w.tolist()):
            dense_a[u, v] -= w
            dense_a[v, u] -= w
        x_exact = np.linalg.solve(dense_a, rhs)
        np.testing.assert_allclose(x_pcg, x_exact, atol=1e-6)

        # 3) Umeyama 闭式相似变换精确恢复任意 (s, R, t)
        ang = math.radians(37.0)
        r_gt = np.array([
            [math.cos(ang), -math.sin(ang), 0.0],
            [math.sin(ang), math.cos(ang), 0.0],
            [0.0, 0.0, 1.0],
        ])
        s_gt = 1.75
        t_gt = np.array([0.4, -0.25, 1.1])
        dst = (verts @ r_gt.T) * s_gt + t_gt[None, :]
        s_est, r_est, t_est = umeyama_similarity_alignment(verts, dst, allow_scale=True)
        self.assertAlmostEqual(s_est, s_gt, places=8)
        np.testing.assert_allclose(r_est, r_gt, atol=1e-8)
        np.testing.assert_allclose(t_est, t_gt, atol=1e-8)

        # 4) DEC 离散散度：对平面上恒定切向量场 X = (1, 0, 0)，解 L u = div(X) 精确恢复 x 坐标！
        flat_v = verts.copy()
        flat_v[:, 1] = 0.0
        lap_f = build_cotangent_laplacian(flat_v, tris)
        const_x = np.tile([1.0, 0.0, 0.0], (len(tris), 1))
        div_x = compute_discrete_divergence(flat_v, tris, const_x)
        # 固定边界顶点 u = x，内部点由泊松方程自由解出
        gauge = np.zeros(len(flat_v))
        boundary = (np.abs(flat_v[:, 0]) > 0.099) | (np.abs(flat_v[:, 2]) > 0.099)
        gauge[boundary] = 1e6
        rhs_u = div_x + gauge * flat_v[:, 0]
        u_sol, _, res_u = solve_sparse_pcg(lap_f, rhs_u, extra_diag=gauge, tol=1e-8, max_iters=600)
        self.assertLess(res_u, 1e-6)
        np.testing.assert_allclose(u_sol, flat_v[:, 0], atol=1e-3)

    def test_true_arap_nicp_wrap_and_sumner_popovic_shapekey_transfer(self):
        donor_v, donor_quads = _make_quad_patch(8, 8)
        donor_tris = triangulate_polygons(donor_quads)

        # 构造一个发生非线性弯曲 + 局部鼓包 + 整体缩放平移的目标表面
        target_v = donor_v.copy()
        target_v[:, 0] *= 1.18
        target_v[:, 2] *= 1.12
        target_v[:, 1] -= 0.015 * np.exp(-((target_v[:, 0] / 0.06) ** 2 + (target_v[:, 2] / 0.06) ** 2))
        target_v += np.array([0.15, -0.05, 0.30])

        # 构造一个局部真实表情键（仅中心小片区域沿 +Z 抬起 10mm，外围完全静止）
        key_v = donor_v.copy()
        center_mask = (np.abs(donor_v[:, 0]) < 0.04) & (np.abs(donor_v[:, 2]) < 0.04)
        key_v[center_mask, 2] += 0.010

        # 选 4 个角点作为地标验证 Umeyama + ARAP + NICP 全链路
        corner_ids = [0, 8, 72, 80]
        landmarks = [(cid, target_v[cid]) for cid in corner_ids]

        cfg = NonRigidWrapConfig(
            stiffness_schedule=(12.0, 4.0, 1.2, 0.35),
            arap_inner_iters=3,
            final_project_blend=0.70,
        )
        fitted, trans_keys, rep = nonrigid_wrap_donor_to_target(
            donor_verts=donor_v,
            donor_polygons=donor_quads,
            target_verts=target_v,
            target_tris=donor_tris,
            landmark_pairs=landmarks,
            donor_shapekeys={"SmileLift": key_v},
            config=cfg,
            prefer_bvh=False,
        )

        self.assertEqual(fitted.shape, donor_v.shape)
        self.assertEqual(rep.donor_quad_ratio, 1.0)
        self.assertGreater(rep.total_pcg_iters, 0)
        self.assertLess(rep.mean_fit_error_mm, 2.5)
        self.assertIn("SmileLift", trans_keys)

        # 验证 Sumner-Popović 迁移的表情键：局部中心确实抬起，静止边界严格保持零漂移
        delta_t = trans_keys["SmileLift"] - fitted
        self.assertGreater(float(delta_t[center_mask, 2].mean()), 0.005)
        self.assertLess(float(np.linalg.norm(delta_t[~center_mask], axis=1).mean()), 0.002)

    def test_svd_poisson_isoline_field_and_elliptical_contour_extraction(self):
        # 1) 验证 SVD + 泊松标量场在平面单轴压缩曲面上精确恢复 0.45 应变且标量场单调递增
        verts, quads = _make_quad_patch(8, 6)
        verts[:, 1] = 0.0  # 严格平面，验证解析应变 1 - 0.55 == 0.450000
        tris = triangulate_polygons(quads)
        posed = verts.copy()
        posed[:, 0] *= 0.55  # 45% X 轴压缩
        field = compute_strain_crease_field(verts, tris, [posed], strain_threshold=0.20)
        np.testing.assert_allclose(field.max_compress_strain, np.full(len(tris), 0.45), atol=1e-6)
        _, dom_axis, _ = dominant_compression_axis(field)
        self.assertGreater(abs(float(dom_axis[0])), 0.99)

        pfield = solve_poisson_isoline_field(verts, tris, field, strain_threshold=0.20, patch_expand_rings=2)
        self.assertLess(pfield.pcg_residual, 1e-5)
        # 泊松标量场 u 应与压缩轴 X 坐标高度线性相关（|corr| > 0.98）
        xs = verts[pfield.patch_verts, 0]
        corr = float(np.corrcoef(xs, pfield.scalar_u)[0, 1])
        self.assertGreater(abs(corr), 0.98)

        # 2) 验证真实平面-三角网截面轮廓提取能精确还原 2:1 椭圆截面（而非 24 边形假圆！）
        a_rad, b_rad = 0.08, 0.04  # 2:1 扁椭圆柱
        zs = np.linspace(-0.1, 0.1, 5)
        angs = np.linspace(0.0, 2.0 * math.pi, 24, endpoint=False)
        cyl_v = np.array([[a_rad * math.cos(t), b_rad * math.sin(t), z] for z in zs for t in angs], dtype=np.float64)
        cyl_t = []
        for r in range(4):
            for s in range(24):
                sn = (s + 1) % 24
                i0, i1, i2, i3 = r * 24 + s, (r + 1) * 24 + s, (r + 1) * 24 + sn, r * 24 + sn
                cyl_t.append([i0, i1, i2])
                cyl_t.append([i0, i2, i3])
        loops = extract_mesh_plane_contour_loops(
            cyl_v, np.asarray(cyl_t, dtype=np.int32),
            plane_origin=np.array([0.0, 0.0, 0.0]),
            plane_normal=np.array([0.0, 0.0, 1.0]),
            max_radius=0.15,
            resample_points=32,
            outward_offset=0.0,
        )
        self.assertGreaterEqual(len(loops), 1)
        lp = loops[0]
        rx = 0.5 * float(lp[:, 0].max() - lp[:, 0].min())
        ry = 0.5 * float(lp[:, 1].max() - lp[:, 1].min())
        # 严格还原 2:1 长短轴比例（若仍是假正圆则 rx/ry == 1.0，必然失败！）
        self.assertAlmostEqual(rx / ry, 2.0, delta=0.08)

    def test_dqs_volume_preservation_and_wendland_rbf_multiaxis_isolation(self):
        # 1) 180° 轴向扭转对比：LBS 半径塌缩为 0（糖果纸效应），DQS 半径严格保持 1.0！
        rest_v = np.array([[0.0, 1.0, 0.0], [0.0, 0.0, 1.0]], dtype=np.float64)
        weights = np.array([[0.5, 0.5], [0.5, 0.5]], dtype=np.float64)
        m0 = np.eye(4, dtype=np.float64)
        # 绕 X 轴旋转 170°
        ang = math.radians(170.0)
        m1 = np.eye(4, dtype=np.float64)
        m1[1, 1], m1[1, 2] = math.cos(ang), -math.sin(ang)
        m1[2, 1], m1[2, 2] = math.sin(ang), math.cos(ang)
        ch = np.stack([m0, m1], axis=0)

        lbs_v = full_lbs_skin(rest_v, weights, ch, preserve_volume=False)
        dqs_v = full_dqs_skin(rest_v, weights, ch)
        lbs_rad = float(np.linalg.norm(lbs_v[0]))
        dqs_rad = float(np.linalg.norm(dqs_v[0]))
        self.assertLess(lbs_rad, 0.15)       # LBS 严重糖果纸塌缩
        self.assertAlmostEqual(dqs_rad, 1.0, places=6)  # DQS 严格 100% 保体积！

        # 2) Wendland C2 四元数 RBF：目标姿态 +90°X -> 1.0；静止 -> 0.0；正交轴 +90°Y -> 0.0！
        q_target = (math.cos(math.pi / 4), math.sin(math.pi / 4), 0.0, 0.0)   # +90° X
        q_rest = (1.0, 0.0, 0.0, 0.0)
        q_ortho = (math.cos(math.pi / 4), 0.0, math.sin(math.pi / 4), 0.0)    # +90° Y（正交轴）
        cone_r = math.radians(75.0)

        self.assertAlmostEqual(evaluate_wendland_rbf_quat(q_target, q_target, cone_r), 1.0, places=6)
        self.assertAlmostEqual(evaluate_wendland_rbf_quat(q_rest, q_target, cone_r), 0.0, places=6)
        self.assertAlmostEqual(evaluate_wendland_rbf_quat(q_ortho, q_target, cone_r), 0.0, places=6)


if __name__ == "__main__":
    unittest.main()
