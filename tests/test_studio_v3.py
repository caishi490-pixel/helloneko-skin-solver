"""单元测试 — 验证野生 AI 穿衣、真光追+精确 EDT Face SDF 与拓扑审计模块。"""

from __future__ import annotations

import unittest
import numpy as np

from hello_neko_skin_repair.anime_npr_polish import (
    compute_coincident_smooth_normals,
    compute_ellipsoidal_face_normals,
    compute_face_sdf_image_array,
    exact_edt_2d,
)
from hello_neko_skin_repair.mesh_cleanup_fit import (
    barycentric_weights_for_points,
    diffuse_weights_on_graph,
    limit_weights_top_k,
)
from hello_neko_skin_repair.retopo_audit import (
    audit_mesh_topology_arrays,
    compute_edge_flow_alignment_score,
)


class TestStudioV3(unittest.TestCase):
    def test_exact_edt_2d_matches_bruteforce_euclidean_distance(self):
        rng = np.random.default_rng(123)
        mask = rng.random((32, 36)) > 0.15
        edt = exact_edt_2d(mask)

        # 与暴力欧氏距离真值逐像素核对（容差 1e-10，零近似）
        zeros_y, zeros_x = np.nonzero(~mask)
        yy, xx = np.meshgrid(np.arange(32), np.arange(36), indexing="ij")
        bf = np.min(
            np.sqrt((yy[:, :, None] - zeros_y[None, None, :]) ** 2 + (xx[:, :, None] - zeros_x[None, None, :]) ** 2),
            axis=2,
        )
        np.testing.assert_allclose(edt, bf, atol=1e-10)

    def test_limit_top4_and_graph_diffusion(self):
        rng = np.random.default_rng(7)
        w = rng.uniform(0.0, 1.0, size=(20, 10))
        limited = limit_weights_top_k(w, max_influences=4)
        self.assertLessEqual(int(np.max(np.count_nonzero(limited > 0, axis=1))), 4)
        np.testing.assert_allclose(limited.sum(axis=1), np.ones(20), atol=1e-10)

        tris = np.array([[0, 1, 2], [1, 3, 2]], dtype=np.int32)
        anchor_w = np.zeros((4, 2), dtype=np.float64)
        anchor_w[0] = [1.0, 0.0]
        anchor_w[3] = [0.0, 1.0]
        conf = np.array([1.0, 0.0, 0.0, 1.0])
        diffused = diffuse_weights_on_graph(tris, 4, anchor_w, conf, iterations=30)
        np.testing.assert_allclose(diffused.sum(axis=1), np.ones(4), atol=1e-10)
        self.assertAlmostEqual(float(diffused[1, 0]), 0.5, places=1)
        self.assertAlmostEqual(float(diffused[2, 1]), 0.5, places=1)

        tri = np.array([[[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0]]])
        pt = np.array([[1.0 / 3.0, 1.0 / 3.0, 0.0]])
        bary = barycentric_weights_for_points(pt, tri)
        np.testing.assert_allclose(bary[0], [1 / 3, 1 / 3, 1 / 3], atol=1e-10)

    def test_raytraced_self_shadow_face_sdf_and_offcenter_uv_symmetry(self):
        # 构造带真实高挺鼻梁的 3D 脸面（面向 -Y），故意把 UV 岛放在偏左侧 [0.10, 0.40] 测试局部对称！
        u_vals = np.linspace(-0.8, 0.8, 11)
        v_vals = np.linspace(-0.8, 0.8, 11)
        verts, uvs, tris = [], [], []
        for j, vz in enumerate(v_vals):
            for i, ux in enumerate(u_vals):
                # 脸底曲面 + 明显向前凸起的 3D 鼻梁（会在斜光下对脸颊产生真实 3D 自遮挡阴影）
                nose = 0.035 * np.exp(-((ux / 0.12) ** 2 + (vz / 0.25) ** 2))
                y = -0.05 * np.sqrt(max(0.05, 1.0 - 0.35 * (ux * ux + vz * vz))) - nose
                verts.append([ux * 0.1, y, vz * 0.1])
                uvs.append([0.10 + 0.30 * (i / 10.0), 0.15 + 0.70 * (j / 10.0)])
        for j in range(10):
            for i in range(10):
                a = j * 11 + i
                b = a + 1
                c = a + 11
                d = c + 1
                tris.append([a, b, c])
                tris.append([b, d, c])
        verts = np.asarray(verts, dtype=np.float64)
        uvs = np.asarray(uvs, dtype=np.float64)
        tris = np.asarray(tris, dtype=np.int32)

        orig_n = np.tile([0.0, -1.0, 0.0], (len(verts), 1))
        orig_n[60] = np.array([0.8, -0.6, 0.0])
        smoothed, _ = compute_ellipsoidal_face_normals(verts, orig_n, np.ones(len(verts), bool), blend_factor=0.9)
        self.assertLess(abs(float(smoothed[60, 0])), 0.25)

        sdf_img, cov, ray_hits, sym_u, _ = compute_face_sdf_image_array(
            verts, smoothed, tris, uvs, resolution=64, angle_steps=16, symmetrize=True, prefer_bvh=False
        )
        self.assertEqual(sdf_img.shape, (64, 64))
        self.assertGreater(cov, 300)
        # 必须发生真实的 3D 光线自遮挡命中（鼻梁投射阴影到脸颊）
        self.assertGreater(ray_hits, 50)
        # UV 岛位于 [0.10, 0.40]，真实对称中轴必须在 ~0.25 附近，绝不是写死的 0.50！
        self.assertAlmostEqual(sym_u, 0.25, delta=0.05)

        # 重合拆分顶点描边法线焊接测试
        dup_verts = np.vstack([verts[:4], verts[0:1]])
        dup_tris = np.array([[0, 1, 2], [4, 2, 3]], dtype=np.int32)
        sn, ng = compute_coincident_smooth_normals(dup_verts, dup_tris)
        self.assertEqual(ng, 4)
        np.testing.assert_allclose(sn[0], sn[4], atol=1e-12)

    def test_anatomical_topology_quad_vs_diagonal_scoring(self):
        verts = np.asarray([[float(i) * 0.1, float(j) * 0.1, 0.0] for j in range(5) for i in range(5)], dtype=np.float64)
        quads = [[j * 5 + i, j * 5 + i + 1, j * 5 + i + 6, j * 5 + i + 5] for j in range(4) for i in range(4)]

        rep_q = audit_mesh_topology_arrays(
            verts, quads, "CleanQuadGrid",
            joint_specs=[("Elbow", np.array([0.2, 0.2, 0.0]), np.array([1.0, 0.0, 0.0]), 0.25)],
        )
        self.assertAlmostEqual(rep_q.quad_ratio, 1.0)
        self.assertEqual(rep_q.valence_6plus_poles, 0)
        self.assertGreater(rep_q.joint_scores[0].flow_alignment_score, 99.0)
        self.assertGreater(rep_q.overall_animation_score, 95.0)

        diag_edges = np.array([[0, 6], [6, 12], [12, 18]], dtype=np.int32)
        diag_score = compute_edge_flow_alignment_score(verts, diag_edges, np.array([1.0, 0.0, 0.0]))
        self.assertLess(diag_score, 5.0)


if __name__ == "__main__":
    unittest.main()
