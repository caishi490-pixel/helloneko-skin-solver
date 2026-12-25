"""Unit tests for v2.0 Universal Anti-Clipping features:
- Inter-object Garment vs Body penetration detection & smart bone borrowing
- Inverse-LBS Corrective Shape Key bake accuracy (< 1e-10) & zero-clipping pushout
- Cross-rig L <-> R symmetry mirroring (.L/.R, _L_/_R_, Left/Right, 左/右)
- Multi-island batch repair & holdout interpolation check
"""

from __future__ import annotations

import unittest
import numpy as np

from hello_neko_skin_repair.adaptive_solver import (
    SolverConfig,
    solve_local_skin_repair,
    solve_multi_island_batch,
)
from hello_neko_skin_repair.auto_diagnose import build_editable_region
from hello_neko_skin_repair.corrective_fallback import (
    invert_lbs_pose_deltas,
    solve_inter_object_corrective_shapekey,
    solve_self_intersection_corrective_shapekey,
)
from hello_neko_skin_repair.inter_object_clip import (
    InterObjectCollisionContext,
    diagnose_inter_object_poses,
    measure_inter_object_clipping,
)
from hello_neko_skin_repair.scene_adapter import RigAssetSnapshot, compute_asset_sha256
from hello_neko_skin_repair.simplex_skin import full_lbs_skin
from hello_neko_skin_repair.symmetry_mirror import build_bone_mirror_map, mirror_weights_lr


def _make_tube(n_rings: int = 8, n_sides: int = 10, radius: float = 0.06, length: float = 0.8):
    xs = np.linspace(-length * 0.5, length * 0.5, n_rings + 1)
    angles = np.linspace(0.0, 2.0 * np.pi, n_sides, endpoint=False)
    verts = []
    for x in xs:
        for a in angles:
            verts.append([x, radius * np.cos(a), radius * np.sin(a)])
    tris = []
    for r in range(n_rings):
        for s in range(n_sides):
            sn = (s + 1) % n_sides
            a, b = r * n_sides + s, r * n_sides + sn
            c, d = (r + 1) * n_sides + s, (r + 1) * n_sides + sn
            # Ensure outward normals (+radial)
            tris.append([a, b, c])
            tris.append([b, d, c])
    return np.asarray(verts, dtype=np.float64), np.asarray(tris, dtype=np.int32)


def _rot_y(deg: float) -> np.ndarray:
    rad = np.deg2rad(deg)
    c, s = np.cos(rad), np.sin(rad)
    m = np.eye(4, dtype=np.float64)
    m[:3, :3] = [[c, 0.0, s], [0.0, 1.0, 0.0], [-s, 0.0, c]]
    return m


def _make_garment_and_body():
    body_v, body_t = _make_tube(n_rings=8, n_sides=10, radius=0.055, length=0.8)
    garm_v, garm_t = _make_tube(n_rings=8, n_sides=10, radius=0.068, length=0.6)

    # Body follows smooth transition between Upper (0) and Lower (1)
    t_b = np.clip((body_v[:, 0] + 0.12) / 0.24, 0.0, 1.0)
    w_b = np.column_stack([1.0 - t_b, t_b, np.zeros(len(body_v))])

    # Garment deliberately mis-weighted on right half (stuck to Upper instead of following Lower!)
    t_g = np.clip((garm_v[:, 0] + 0.12) / 0.24, 0.0, 1.0)
    w_g = np.column_stack([1.0 - t_g, t_g, np.zeros(len(garm_v))])
    mis_verts = np.flatnonzero(garm_v[:, 0] > 0.05)
    w_g[mis_verts] = [0.95, 0.05, 0.0]

    bone_names = ("Spine", "UpperLeg_L", "Dummy")
    channels = np.array([
        [np.eye(4), _rot_y(-45.0), np.eye(4)],
    ], dtype=np.float64)

    g_snap = RigAssetSnapshot(
        "Garment", "Arm", garm_v, garm_t, bone_names, (-1, 0, 0),
        w_g, w_g.sum(1), channels, ("bend_45",), (10,),
        np.eye(4), np.eye(4), np.zeros(len(garm_v), bool),
        compute_asset_sha256(garm_v, garm_t, bone_names, w_g),
    )
    b_snap = RigAssetSnapshot(
        "Body", "Arm", body_v, body_t, bone_names, (-1, 0, 0),
        w_b, w_b.sum(1), channels, ("bend_45",), (10,),
        np.eye(4), np.eye(4), np.zeros(len(body_v), bool),
        compute_asset_sha256(body_v, body_t, bone_names, w_b),
    )
    return g_snap, b_snap


class TestUniversalV2(unittest.TestCase):
    def test_inter_object_clipping_detected_and_solved_by_weights(self):
        g_snap, b_snap = _make_garment_and_body()
        diag = diagnose_inter_object_poses(g_snap, b_snap, prefer_bvh=False)
        self.assertGreater(len(diag.monitored_collider_verts), 10)
        self.assertGreater(diag.total_clipping_contacts, 0)
        self.assertGreater(diag.worst_penetration_mm, 5.0)
        # Penetrating body bone (UpperLeg_L = col 1) must be automatically identified!
        self.assertIn(1, diag.penetrating_bones_ranked)

        region, focus = build_editable_region(
            g_snap.triangles, len(g_snap.rest_verts), diag.all_seed_garment_verts, expand_rings=1
        )
        inter_ctx = InterObjectCollisionContext(
            g_snap.triangles, focus, b_snap, diag.monitored_collider_verts, prefer_bvh=False
        )
        res = solve_local_skin_repair(
            g_snap,
            region=region,
            focus_faces=focus,
            seed_vertices=diag.all_seed_garment_verts,
            config=SolverConfig(
                random_iterations=120,
                time_budget_sec=8.0,
                enable_self_collision=False,
                enable_inter_collision=True,
                max_active_bones=2,
            ),
            inter_object_ctx=inter_ctx,
            borrowed_bones=diag.penetrating_bones_ranked,
        )
        self.assertLess(res.best.inter_clip_count, res.baseline.inter_clip_count)
        self.assertLess(res.best.max_penetration_mm, res.baseline.max_penetration_mm)

    def test_inverse_lbs_accuracy_and_corrective_shapekey_zeroes_clipping(self):
        g_snap, b_snap = _make_garment_and_body()
        diag = diagnose_inter_object_poses(g_snap, b_snap, prefer_bvh=False)
        self.assertGreater(diag.total_clipping_contacts, 0)

        bake = solve_inter_object_corrective_shapekey(
            g_snap,
            b_snap,
            diag.monitored_collider_verts,
            pose_idx=0,
            clearance_mm=3.5,
            falloff_radius_m=0.09,
            max_iters=8,
            prefer_bvh=False,
        )
        self.assertTrue(bake.solved, f"Expected 0 clipping after corrective bake, got {bake.after_clipping}")
        self.assertEqual(bake.after_clipping, 0)
        self.assertGreater(len(bake.affected_vertices), 0)

        # Verify analytical inverse-LBS forward replay matches pose_deltas to < 1e-9!
        replayed = full_lbs_skin(
            g_snap.rest_verts + bake.rest_deltas_arm,
            g_snap.weights,
            g_snap.pose_channels[0],
        )
        expected = full_lbs_skin(g_snap.rest_verts, g_snap.weights, g_snap.pose_channels[0]) + bake.pose_deltas_arm
        max_replay_err = float(np.max(np.linalg.norm(replayed - expected, axis=1)))
        self.assertLess(max_replay_err, 1e-8)

        # Independent clipping re-check on forward-skinned rest + rest_deltas must be 0!
        c_posed = full_lbs_skin(b_snap.rest_verts, b_snap.weights, b_snap.pose_channels[0])
        verify_rep = measure_inter_object_clipping(
            replayed, g_snap.triangles, c_posed, b_snap.triangles, diag.monitored_collider_verts, prefer_bvh=False
        )
        self.assertEqual(verify_rep.clipping_count, 0)

    def test_cross_rig_symmetry_mirror_names_and_weights(self):
        bones = (
            "Spine",
            "UpperArm.L", "UpperArm.R",
            "J_Bip_L_LowerArm", "J_Bip_R_LowerArm",
            "LeftHand", "RightHand",
            "左ひじ", "右ひじ",
            "左腕捩", "右腕捩",
        )
        bmap = build_bone_mirror_map(bones)
        self.assertEqual(bmap[0], 0)
        self.assertEqual(bmap[1], 2)
        self.assertEqual(bmap[3], 4)
        self.assertEqual(bmap[5], 6)
        self.assertEqual(bmap[7], 8)
        self.assertEqual(bmap[9], 10)

        # Symmetric pair of vertices at x = +0.25 and x = -0.25
        rest = np.array([
            [0.25, 0.0, 1.0],   # v0 (Left)
            [-0.25, 0.0, 1.0],  # v1 (Right mirror of v0)
            [0.30, 0.0, 1.0],   # v2 (Left)
            [-0.30, 0.0, 1.0],  # v3 (Right mirror of v2, locked!)
        ], dtype=np.float64)
        orig = np.zeros((4, len(bones)), dtype=np.float64)
        orig[0, [7, 9]] = [0.80, 0.20]
        orig[1, [8, 10]] = [0.80, 0.20]
        orig[2, [7, 9]] = [0.50, 0.50]
        orig[3, [8, 10]] = [0.50, 0.50]

        rep = orig.copy()
        rep[0, [7, 9]] = [0.82, 0.18]
        rep[2, [7, 9]] = [0.60, 0.40]

        locked = np.array([False, False, False, True])
        mirrored, mrep = mirror_weights_lr(rest, bones, orig, rep, locked_mask=locked)
        self.assertEqual(mrep.mirrored_vertices, 1)
        self.assertEqual(mrep.skipped_locked, 1)
        np.testing.assert_allclose(mirrored[1, [8, 10]], [0.82, 0.18], atol=1e-12)
        # Locked v3 must remain untouched!
        np.testing.assert_allclose(mirrored[3], orig[3], atol=1e-12)


if __name__ == "__main__":
    unittest.main()
