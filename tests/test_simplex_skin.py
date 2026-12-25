"""Unit tests for Puzzle 2: K-bone simplex redistribution, incremental LBS, and SVD metrics."""

from __future__ import annotations

import unittest
import numpy as np

from hello_neko_skin_repair.simplex_skin import (
    DeformationMetricContext,
    IncrementalLBSContext,
    SimplexSmoothnessContext,
    apply_simplex_redistribution,
    full_lbs_skin,
    infer_active_bones_for_region,
    project_rows_to_simplex,
    project_to_simplex_1d,
    quality_regression,
)


def _rot_z(deg: float, pivot=(0.0, 0.0, 0.0)) -> np.ndarray:
    rad = np.deg2rad(deg)
    c, s = np.cos(rad), np.sin(rad)
    r = np.array([[c, -s, 0.0], [s, c, 0.0], [0.0, 0.0, 1.0]], dtype=np.float64)
    p = np.asarray(pivot, dtype=np.float64)
    m = np.eye(4, dtype=np.float64)
    m[:3, :3] = r
    m[:3, 3] = p - r @ p
    return m


class TestSimplexSkin(unittest.TestCase):
    def test_simplex_projection_properties(self):
        pts = np.array([
            [0.2, 0.8],
            [-0.5, 1.7],
            [0.3, 0.3, 0.3],
            [-2.0, -3.0, -4.0],
            [0.1, 0.5, -0.2, 0.9],
        ], dtype=object)
        for row in pts:
            proj = project_to_simplex_1d(np.asarray(row, dtype=np.float64))
            self.assertGreaterEqual(proj.min(), -1e-15)
            self.assertAlmostEqual(float(proj.sum()), 1.0, places=12)

        mat = np.array([
            [0.2, 0.3, 0.5, 0.0],
            [-0.4, 1.2, 0.6, -0.1],
            [0.0, 0.0, 0.0, 0.0],
        ], dtype=np.float64)
        proj_mat = project_rows_to_simplex(mat)
        self.assertTrue(np.all(proj_mat >= -1e-15))
        np.testing.assert_allclose(proj_mat.sum(axis=1), np.ones(3), atol=1e-12)

    def test_k_bone_redistribution_conserves_non_active_weights(self):
        # 5 vertices, 5 bones; active bones = (1, 2, 3), locked bones = (0, 4)
        w = np.array([
            [0.2, 0.3, 0.3, 0.1, 0.1],
            [0.1, 0.4, 0.2, 0.2, 0.1],
            [0.5, 0.0, 0.0, 0.0, 0.5],  # zero active sum -> untouched
            [0.0, 0.25, 0.50, 0.25, 0.0],
            [0.3, 0.2, 0.2, 0.2, 0.1],  # outside region -> untouched
        ], dtype=np.float64)
        region = np.array([0, 1, 2, 3], dtype=np.int32)
        active_bones = (1, 2, 3)
        new_shares = np.array([
            [0.1, 0.2, 0.7],
            [0.6, 0.3, 0.1],
            [0.33, 0.33, 0.34],
            [0.0, 0.1, 0.9],
        ], dtype=np.float64)
        out = apply_simplex_redistribution(w, region, active_bones, new_shares)

        # Row sums conserved to machine precision
        np.testing.assert_allclose(out.sum(axis=1), w.sum(axis=1), atol=1e-12)
        # Non-active bones strictly unchanged
        np.testing.assert_array_equal(out[:, [0, 4]], w[:, [0, 4]])
        # Outside region strictly unchanged
        np.testing.assert_array_equal(out[4], w[4])
        # Vertex 2 had 0 active sum -> strictly unchanged
        np.testing.assert_array_equal(out[2], w[2])
        # Active bone sum on vertex 0 is 0.7 -> [0.07, 0.14, 0.49]
        np.testing.assert_allclose(out[0, [1, 2, 3]], [0.07, 0.14, 0.49], atol=1e-12)

    def test_incremental_lbs_matches_full_lbs_for_k4_bones(self):
        rng = np.random.default_rng(42)
        n_verts, n_bones, n_poses = 40, 6, 3
        rest = rng.uniform(-1.0, 1.0, size=(n_verts, 3))
        raw_w = rng.uniform(0.0, 1.0, size=(n_verts, n_bones))
        weights = raw_w / raw_w.sum(axis=1, keepdims=True)

        channels = np.tile(np.eye(4), (n_poses, n_bones, 1, 1))
        for p in range(n_poses):
            for b in range(n_bones):
                channels[p, b] = _rot_z(15.0 * (p + 1) * (b + 1), pivot=(0.1 * b, -0.05 * p, 0.0))
                channels[p, b, :3, 3] += rng.uniform(-0.1, 0.1, size=3)

        region = np.array([2, 5, 9, 14, 23, 31], dtype=np.int32)
        active_bones = (0, 2, 3, 5)
        lbs = IncrementalLBSContext.build(rest, weights, channels, region, active_bones)

        cand_shares = project_rows_to_simplex(rng.uniform(-0.2, 1.2, size=(len(region), len(active_bones))))
        cand_weights = apply_simplex_redistribution(weights, region, active_bones, cand_shares)

        for p in range(n_poses):
            inc_verts = lbs.skin_pose(p, cand_shares)
            ref_verts = full_lbs_skin(rest, cand_weights, channels[p])
            np.testing.assert_allclose(inc_verts, ref_verts, atol=1e-12)

    def test_infer_active_bones_and_degenerate_metric_safety(self):
        w = np.zeros((10, 5), dtype=np.float64)
        w[:, 1] = 0.5
        w[:, 3] = 0.35
        w[:, 4] = 0.14
        w[:, 0] = 0.01  # below min_region_share=0.015
        bones = infer_active_bones_for_region(w, np.arange(10), max_bones=4, min_region_share=0.015)
        self.assertEqual(bones, (1, 3, 4))

        # Include a degenerate triangle to verify Cholesky never crashes
        rest = np.array([
            [0.0, 0.0, 0.0],
            [1.0, 0.0, 0.0],
            [0.0, 1.0, 0.0],
            [1.0, 1.0, 0.0],
        ], dtype=np.float64)
        tris = np.array([[0, 1, 2], [1, 3, 2], [0, 0, 1]], dtype=np.int32)
        ctx = DeformationMetricContext(rest, tris, np.array([0, 1, 2], dtype=np.int32))
        m_rest = ctx.evaluate(rest)
        self.assertAlmostEqual(m_rest["min_area"], 1.0, places=6)
        self.assertAlmostEqual(m_rest["max_stretch"], 1.0, places=6)
        self.assertEqual(m_rest["marked"], 0)

        stretched = rest.copy()
        stretched[3, 0] = 3.0
        m_st = ctx.evaluate(stretched)
        reg = quality_regression(m_rest, m_st)
        self.assertGreater(reg["stretch"], 0.5)

        smooth = SimplexSmoothnessContext(tris[:2], w[:4], np.array([1, 2]), (1, 3))
        val = smooth.evaluate(np.array([[0.5, 0.5], [0.5, 0.5]]))
        self.assertGreaterEqual(val, 0.0)


if __name__ == "__main__":
    unittest.main()
