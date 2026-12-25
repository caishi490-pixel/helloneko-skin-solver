"""Unit tests for Puzzle 4: Adaptive multiscale solver, K=3 simplex, budget, and triage."""

from __future__ import annotations

import unittest
import numpy as np

from hello_neko_skin_repair.adaptive_solver import SolverConfig, solve_local_skin_repair
from hello_neko_skin_repair.auto_diagnose import build_editable_region, diagnose_snapshot_poses
from hello_neko_skin_repair.diff_io import validate_weights_invariants
from hello_neko_skin_repair.scene_adapter import RigAssetSnapshot, compute_asset_sha256


def _build_hinge_tube(n_rings: int = 12, n_sides: int = 8, radius: float = 0.08, length: float = 1.2):
    """Create a closed cylinder along X from x=-length/2 to +length/2 with a joint at x=0."""
    xs = np.linspace(-length * 0.5, length * 0.5, n_rings + 1)
    angles = np.linspace(0.0, 2.0 * np.pi, n_sides, endpoint=False)
    verts = []
    for x in xs:
        for a in angles:
            verts.append([x, radius * np.cos(a), radius * np.sin(a)])
    verts_arr = np.asarray(verts, dtype=np.float64)

    tris = []
    for r in range(n_rings):
        for s in range(n_sides):
            s_next = (s + 1) % n_sides
            a = r * n_sides + s
            b = r * n_sides + s_next
            c = (r + 1) * n_sides + s
            d = (r + 1) * n_sides + s_next
            tris.append([a, c, b])
            tris.append([b, c, d])
    return verts_arr, np.asarray(tris, dtype=np.int32)


def _rot_y(deg: float, pivot=(0.0, 0.0, 0.0)) -> np.ndarray:
    rad = np.deg2rad(deg)
    c, s = np.cos(rad), np.sin(rad)
    r = np.array([[c, 0.0, s], [0.0, 1.0, 0.0], [-s, 0.0, c]], dtype=np.float64)
    p = np.asarray(pivot, dtype=np.float64)
    m = np.eye(4, dtype=np.float64)
    m[:3, :3] = r
    m[:3, 3] = p - r @ p
    return m


def _rot_x(deg: float, pivot=(0.0, 0.0, 0.0)) -> np.ndarray:
    rad = np.deg2rad(deg)
    c, s = np.cos(rad), np.sin(rad)
    r = np.array([[1.0, 0.0, 0.0], [0.0, c, -s], [0.0, s, c]], dtype=np.float64)
    p = np.asarray(pivot, dtype=np.float64)
    m = np.eye(4, dtype=np.float64)
    m[:3, :3] = r
    m[:3, 3] = p - r @ p
    return m


class TestAdaptiveSolver(unittest.TestCase):
    def test_solves_pinched_2bone_elbow_and_finds_narrow_window(self):
        rest, tris = _build_hinge_tube(n_rings=10, n_sides=8, radius=0.075, length=1.0)
        n_verts = len(rest)

        # Smooth base blend, then deliberately inject a localized 1-vertex weight fault on inner bend
        t = np.clip((rest[:, 0] + 0.16) / 0.32, 0.0, 1.0)
        w = np.column_stack([1.0 - t, t])
        bad_verts = np.flatnonzero((rest[:, 0] > -0.12) & (rest[:, 0] < 0.02) & (rest[:, 2] > 0.06))
        w[bad_verts, 0] = 0.96
        w[bad_verts, 1] = 0.04

        channels = np.array([
            [np.eye(4), _rot_y(-70.0)],
            [np.eye(4), _rot_y(-132.0)],
        ], dtype=np.float64)

        snap = RigAssetSnapshot(
            mesh_name="ElbowTube",
            armature_name="ElbowRig",
            rest_verts=rest,
            triangles=tris,
            bone_names=("UpperArm", "LowerArm"),
            bone_parents=(-1, 0),
            weights=w,
            raw_weight_sums=w.sum(axis=1),
            pose_channels=channels,
            pose_labels=("bend_70", "bend_110"),
            pose_frames=(10, 20),
            mesh_to_arm=np.eye(4),
            arm_to_mesh=np.eye(4),
            locked_mask=np.zeros(n_verts, dtype=bool),
            asset_sha256=compute_asset_sha256(rest, tris, ("UpperArm", "LowerArm"), w),
        )

        diag = diagnose_snapshot_poses(snap, prefer_bvh=False)
        self.assertGreater(diag.total_collisions, 0)

        region, focus = build_editable_region(
            tris, n_verts, diag.all_seed_vertices, expand_rings=1, focus_extra_rings=2
        )
        res = solve_local_skin_repair(
            snap,
            region=region,
            focus_faces=focus,
            seed_vertices=diag.all_seed_vertices,
            config=SolverConfig(random_iterations=120, time_budget_sec=8.0),
        )
        self.assertEqual(res.best.total_collisions, 0)
        self.assertLess(res.best.total_collisions, res.baseline.total_collisions)
        self.assertIn(res.status, ("SOLVED", "PARTIAL_REDUCED"))
        inv = validate_weights_invariants(snap.weights, res.candidate_weights, region, res.active_bones)
        self.assertTrue(inv.valid, inv.errors)

    def test_solves_3bone_simplex_joint_conserving_4th_bone(self):
        rest, tris = _build_hinge_tube(n_rings=10, n_sides=8, radius=0.075, length=1.0)
        n_verts = len(rest)

        # 4 bones: Spine (locked non-active=0.10), Clavicle, UpperArm, Helper
        t = np.clip((rest[:, 0] + 0.16) / 0.32, 0.0, 1.0)
        w = np.zeros((n_verts, 4), dtype=np.float64)
        w[:, 0] = 0.10  # Spine constant background weight
        w[:, 1] = 0.90 * (1.0 - t) * 0.7
        w[:, 2] = 0.90 * t
        w[:, 3] = 0.90 * (1.0 - t) * 0.3

        # Inject a local collision fault on inner bend vertices
        fault = np.flatnonzero((rest[:, 0] > -0.12) & (rest[:, 0] < 0.06) & (rest[:, 2] > 0.03))
        w[fault, 1] = 0.86
        w[fault, 2] = 0.02
        w[fault, 3] = 0.02

        m_id = np.eye(4)
        m_clav = _rot_y(-15.0)
        m_arm = _rot_y(-148.0) @ _rot_x(12.0)
        m_helper = _rot_y(-75.0)
        channels = np.array([[m_id, m_clav, m_arm, m_helper]], dtype=np.float64)

        snap = RigAssetSnapshot(
            mesh_name="ShoulderTube",
            armature_name="ShoulderRig",
            rest_verts=rest,
            triangles=tris,
            bone_names=("Spine", "Clavicle", "UpperArm", "Helper"),
            bone_parents=(-1, 0, 1, 1),
            weights=w,
            raw_weight_sums=w.sum(axis=1),
            pose_channels=channels,
            pose_labels=("shoulder_raise",),
            pose_frames=(1,),
            mesh_to_arm=np.eye(4),
            arm_to_mesh=np.eye(4),
            locked_mask=np.zeros(n_verts, dtype=bool),
            asset_sha256=compute_asset_sha256(rest, tris, ("Spine", "Clavicle", "UpperArm", "Helper"), w),
        )
        diag = diagnose_snapshot_poses(snap, prefer_bvh=False)
        self.assertGreater(diag.total_collisions, 0)
        region, focus = build_editable_region(
            tris, n_verts, diag.all_seed_vertices, expand_rings=1, focus_extra_rings=2
        )
        # Explicitly optimize K=3 simplex (Clavicle, UpperArm, Helper) while Spine stays locked at 0.10
        res = solve_local_skin_repair(
            snap,
            region=region,
            focus_faces=focus,
            active_bones=(1, 2, 3),
            seed_vertices=diag.all_seed_vertices,
            config=SolverConfig(random_iterations=120, time_budget_sec=8.0),
        )
        self.assertEqual(res.best.total_collisions, 0)
        np.testing.assert_allclose(res.candidate_weights[:, 0], snap.weights[:, 0], atol=1e-12)

    def test_narrow_window_082_caught_by_adaptive_refinement(self):
        """Construct a synthetic exact-crossing problem where t=0.80 and t=0.90 fail, but t=0.82 passes."""
        # Two static walls at z=0.80 and z=0.84, and a single moving triangle whose tip moves linearly with t in [0, 1]
        # Vertex 6 moves from z=0.0 (bone 0) to z=1.0 (bone 1).
        # Wall A at z=0.805 blocks t <= 0.80; Wall B at z=0.835 blocks t >= 0.84 (including 0.85 and 0.90);
        # Only the narrow window (0.805, 0.835) centered at 0.82 is collision-free!
        rest = np.array([
            # Wall A (z = 0.805)
            [-0.5, -0.5, 0.805], [0.5, -0.5, 0.805], [0.0, 0.5, 0.805],
            # Wall B (z = 0.835)
            [-0.5, -0.5, 0.835], [0.5, -0.5, 0.835], [0.0, 0.5, 0.835],
            # Moving fin: base fixed at (0, 0, 0.82) and (0.1, 0, 0.82), tip v8 moves along z in [0, 1]
            [-0.05, 0.0, 0.82], [0.05, 0.0, 0.82], [0.0, 0.0, 0.0],
        ], dtype=np.float64)
        tris = np.array([
            [0, 1, 2],
            [3, 4, 5],
            [6, 7, 8],
        ], dtype=np.int32)
        w = np.zeros((9, 2), dtype=np.float64)
        w[:8, 0] = 1.0
        # Start vertex 8 at t=0.50 (far below Wall A; every 0.1 coarse grid point hits a wall!)
        w[8] = [0.50, 0.50]

        m0 = np.eye(4)
        m1 = np.eye(4)
        m1[2, 3] = 1.0  # Bone 1 translates z by +1.0, so v8.z = t * 1.0

        snap = RigAssetSnapshot(
            mesh_name="NarrowGap",
            armature_name="GapRig",
            rest_verts=rest,
            triangles=tris,
            bone_names=("B0", "B1"),
            bone_parents=(-1, 0),
            weights=w,
            raw_weight_sums=w.sum(axis=1),
            pose_channels=np.array([[m0, m1]], dtype=np.float64),
            pose_labels=("gap_pose",),
            pose_frames=(1,),
            mesh_to_arm=np.eye(4),
            arm_to_mesh=np.eye(4),
            locked_mask=np.array([True] * 8 + [False]),
            asset_sha256=compute_asset_sha256(rest, tris, ("B0", "B1"), w),
        )
        # Turn off random search completely so ONLY coarse(0.1) -> adaptive fine(0.02->0.005) solves it!
        res = solve_local_skin_repair(
            snap,
            region=[8],
            focus_faces=[0, 1, 2],
            active_bones=(0, 1),
            seed_vertices=[8],
            config=SolverConfig(random_iterations=0, coarse_step=0.1, medium_step=0.02, fine_step=0.005),
        )
        self.assertEqual(res.best.total_collisions, 0)
        solved_t = float(res.candidate_weights[8, 1])
        self.assertGreaterEqual(solved_t, 0.805)
        self.assertLessEqual(solved_t, 0.835)
        self.assertGreater(res.refinement_hits, 0)

    def test_infeasible_extreme_bend_triggers_triage_and_refuses_apply(self):
        rest, tris = _build_hinge_tube(n_rings=10, n_sides=8, radius=0.09, length=1.0)
        n_verts = len(rest)
        t = np.clip((rest[:, 0] + 0.15) / 0.30, 0.0, 1.0)
        w = np.column_stack([1.0 - t, t])
        # Lock almost all vertices except 1 vertex, while bending 172 degrees -> physically unsolvable by 1 vertex!
        locked = np.ones(n_verts, dtype=bool)
        locked[40] = False

        channels = np.array([[np.eye(4), _rot_y(-172.0)]], dtype=np.float64)
        snap = RigAssetSnapshot(
            mesh_name="ExtremeBend",
            armature_name="ExtremeRig",
            rest_verts=rest,
            triangles=tris,
            bone_names=("Upper", "Lower"),
            bone_parents=(-1, 0),
            weights=w,
            raw_weight_sums=w.sum(axis=1),
            pose_channels=channels,
            pose_labels=("extreme_172",),
            pose_frames=(1,),
            mesh_to_arm=np.eye(4),
            arm_to_mesh=np.eye(4),
            locked_mask=locked,
            asset_sha256=compute_asset_sha256(rest, tris, ("Upper", "Lower"), w),
        )
        diag = diagnose_snapshot_poses(snap, prefer_bvh=False)
        self.assertGreater(diag.total_collisions, 0)
        region, focus = build_editable_region(
            tris, n_verts, [40], expand_rings=1, focus_extra_rings=2, locked_mask=locked
        )
        res = solve_local_skin_repair(
            snap,
            region=region,
            focus_faces=focus,
            config=SolverConfig(random_iterations=30, time_budget_sec=2.0),
        )
        self.assertEqual(res.status, "INFEASIBLE_NEED_HELPER_OR_SHAPEKEY")
        self.assertFalse(res.safe_to_apply)
        self.assertIn("helper bone", res.recommendation.lower())

    def test_cpu_time_budget_triggers_clean_early_stop(self):
        rest, tris = _build_hinge_tube(n_rings=10, n_sides=8, radius=0.08, length=1.0)
        t = np.clip((rest[:, 0] + 0.16) / 0.32, 0.0, 1.0)
        w = np.column_stack([1.0 - t, t])
        bad_verts = np.flatnonzero((rest[:, 0] > -0.12) & (rest[:, 0] < 0.06) & (rest[:, 2] > 0.03))
        w[bad_verts] = [0.96, 0.04]
        channels = np.array([[np.eye(4), _rot_y(-142.0)]], dtype=np.float64)
        snap = RigAssetSnapshot(
            mesh_name="BudgetTube",
            armature_name="BudgetRig",
            rest_verts=rest,
            triangles=tris,
            bone_names=("Upper", "Lower"),
            bone_parents=(-1, 0),
            weights=w,
            raw_weight_sums=w.sum(axis=1),
            pose_channels=channels,
            pose_labels=("bend",),
            pose_frames=(1,),
            mesh_to_arm=np.eye(4),
            arm_to_mesh=np.eye(4),
            locked_mask=np.zeros(len(rest), dtype=bool),
            asset_sha256=compute_asset_sha256(rest, tris, ("Upper", "Lower"), w),
        )
        res = solve_local_skin_repair(
            snap,
            region=np.arange(32, 56),
            focus_faces=np.arange(len(tris)),
            config=SolverConfig(random_iterations=50000, time_budget_sec=0.08),
        )
        self.assertTrue(res.timed_out)
        self.assertLess(res.elapsed_sec, 1.5)


if __name__ == "__main__":
    unittest.main()
