"""Unit tests for Puzzle 3: Auto self-intersection diagnosis and N-ring region builder."""

from __future__ import annotations

import unittest
import numpy as np

from hello_neko_skin_repair.auto_diagnose import (
    LocalCollisionContext,
    build_editable_region,
    detect_self_intersections,
    diagnose_snapshot_poses,
)
from hello_neko_skin_repair.scene_adapter import RigAssetSnapshot, compute_asset_sha256


def _make_strip_mesh(n_seg: int = 8):
    """Create a 2-row triangulated ribbon along X from x=0..n_seg."""
    verts = []
    for i in range(n_seg + 1):
        verts.append([float(i) * 0.1, -0.05, 0.0])
        verts.append([float(i) * 0.1, 0.05, 0.0])
    tris = []
    for i in range(n_seg):
        a, b = 2 * i, 2 * i + 1
        c, d = 2 * (i + 1), 2 * (i + 1) + 1
        tris.append([a, c, b])
        tris.append([b, c, d])
    return np.asarray(verts, dtype=np.float64), np.asarray(tris, dtype=np.int32)


class TestAutoDiagnose(unittest.TestCase):
    def test_detects_non_adjacent_crossing_and_ignores_rest(self):
        rest, tris = _make_strip_mesh(6)
        self.assertEqual(detect_self_intersections(rest, tris, rest, prefer_bvh=False), [])

        # Fold the far end back through the middle interior of the strip
        folded = rest.copy()
        folded[10:, 0] = 0.25
        folded[10:, 1] = np.array([-0.03, 0.03, -0.03, 0.03])
        folded[10:, 2] = np.array([-0.08, -0.08, 0.08, 0.08])
        pairs = detect_self_intersections(folded, tris, rest, prefer_bvh=False)
        self.assertGreater(len(pairs), 0)

        local_ctx = LocalCollisionContext(rest, tris, np.arange(len(tris)))
        self.assertEqual(local_ctx.collision_pairs(folded), pairs)
        self.assertEqual(local_ctx.collision_count(folded), len(pairs))

    def test_n_ring_region_respects_lock_mask(self):
        rest, tris = _make_strip_mesh(6)
        n_verts = len(rest)
        locked = np.zeros(n_verts, dtype=bool)
        locked[[4, 5]] = True
        region, focus_faces = build_editable_region(
            tris,
            n_verts,
            seed_vertices=[6],
            expand_rings=1,
            focus_extra_rings=2,
            locked_mask=locked,
        )
        self.assertIn(6, region.tolist())
        self.assertNotIn(4, region.tolist())
        self.assertNotIn(5, region.tolist())
        self.assertGreater(len(focus_faces), 0)

    def test_diagnose_snapshot_identifies_only_bad_poses(self):
        rest, tris = _make_strip_mesh(4)
        n_verts = len(rest)
        w = np.zeros((n_verts, 2), dtype=np.float64)
        w[:6, 0] = 1.0
        w[6:, 1] = 1.0

        # Pose 0: identity (clean); Pose 1: bone 1 folds back through bone 0 (collision)
        m_id = np.eye(4, dtype=np.float64)
        m_fold = np.eye(4, dtype=np.float64)
        # Rotate bone 1 by 165 deg around Y at x=0.2 so far tip pierces through x=0.1 strip
        rad = np.deg2rad(175.0)
        c, s = np.cos(rad), np.sin(rad)
        r = np.array([[c, 0.0, s], [0.0, 1.0, 0.0], [-s, 0.0, c]], dtype=np.float64)
        piv = np.array([0.2, 0.0, 0.0])
        m_fold[:3, :3] = r
        m_fold[:3, 3] = piv - r @ piv
        # Slightly tilt in Z so the tip pierces the plane z=0
        m_fold[2, 3] += 0.01

        channels = np.array([
            [m_id, m_id],
            [m_id, m_fold],
        ], dtype=np.float64)
        snap = RigAssetSnapshot(
            mesh_name="Strip",
            armature_name="Arm",
            rest_verts=rest,
            triangles=tris,
            bone_names=("Upper", "Lower"),
            bone_parents=(-1, 0),
            weights=w,
            raw_weight_sums=w.sum(axis=1),
            pose_channels=channels,
            pose_labels=("rest", "folded"),
            pose_frames=(1, 15),
            mesh_to_arm=np.eye(4),
            arm_to_mesh=np.eye(4),
            locked_mask=np.zeros(n_verts, dtype=bool),
            asset_sha256=compute_asset_sha256(rest, tris, ("Upper", "Lower"), w),
        )
        rep = diagnose_snapshot_poses(snap, prefer_bvh=False)
        self.assertEqual(rep.per_pose[0].collision_count, 0)
        self.assertGreater(rep.per_pose[1].collision_count, 0)
        self.assertEqual(rep.bad_pose_indices, [1])
        self.assertGreater(len(rep.all_seed_vertices), 0)


if __name__ == "__main__":
    unittest.main()
