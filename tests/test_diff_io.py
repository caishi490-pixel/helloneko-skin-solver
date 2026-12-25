"""Unit tests for Puzzle 5a: weights.diff export, invariant checks, and lossless rollback."""

from __future__ import annotations

from pathlib import Path
import tempfile
import unittest
import numpy as np

from hello_neko_skin_repair.adaptive_solver import EvaluationSummary, RepairResult
from hello_neko_skin_repair.diff_io import (
    apply_diff_to_weights,
    build_weights_diff,
    load_weights_diff,
    rollback_diff_on_weights,
    save_weights_diff,
    validate_weights_invariants,
)
from hello_neko_skin_repair.scene_adapter import RigAssetSnapshot, compute_asset_sha256


class TestDiffIO(unittest.TestCase):
    def test_invariants_catch_violations(self):
        orig = np.array([[0.5, 0.5, 0.0], [0.2, 0.8, 0.0], [0.0, 0.3, 0.7]], dtype=np.float64)
        cand = orig.copy()
        cand[0] = [0.4, 0.6, 0.0]
        rep_ok = validate_weights_invariants(orig, cand, region=[0], active_bones=(0, 1))
        self.assertTrue(rep_ok.valid)

        # Locked violation
        rep_lock = validate_weights_invariants(
            orig, cand, region=[0], active_bones=(0, 1), locked_mask=np.array([True, False, False])
        )
        self.assertFalse(rep_lock.valid)
        self.assertGreater(rep_lock.locked_violations, 0)

        # Non-active bone violation
        cand_bad_bone = orig.copy()
        cand_bad_bone[0] = [0.4, 0.5, 0.1]
        rep_bone = validate_weights_invariants(orig, cand_bad_bone, region=[0], active_bones=(0, 1))
        self.assertFalse(rep_bone.valid)
        self.assertGreater(rep_bone.outside_bone_violations, 0)

    def test_sparse_diff_roundtrip_and_lossless_rollback(self):
        rest = np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0]], dtype=np.float64)
        tris = np.array([[0, 1, 2]], dtype=np.int32)
        bone_names = ("Upper", "Lower", "Helper")
        orig = np.array([
            [0.2, 0.8, 0.0],
            [0.5, 0.4, 0.1],
            [1.0, 0.0, 0.0],
        ], dtype=np.float64)
        cand = orig.copy()
        cand[0] = [0.18, 0.82, 0.0]

        snap = RigAssetSnapshot(
            mesh_name="Demo",
            armature_name="DemoRig",
            rest_verts=rest,
            triangles=tris,
            bone_names=bone_names,
            bone_parents=(-1, 0, 0),
            weights=orig,
            raw_weight_sums=orig.sum(axis=1),
            pose_channels=np.tile(np.eye(4), (1, 3, 1, 1)),
            pose_labels=("f1",),
            pose_frames=(1,),
            mesh_to_arm=np.eye(4),
            arm_to_mesh=np.eye(4),
            locked_mask=np.array([False, True, True]),
            asset_sha256=compute_asset_sha256(rest, tris, bone_names, orig),
        )
        base_ev = EvaluationSummary(2, [2], 0, 0.0, {"area": 0, "compression": 0, "stretch": 0, "angle": 0, "marked": 0}, 0.0, 0.0, 2e9)
        best_ev = EvaluationSummary(0, [0], 0, 0.0, {"area": 0, "compression": 0, "stretch": 0, "angle": 0, "marked": 0}, 0.0, 0.0004, 0.0004)
        res = RepairResult(
            status="SOLVED",
            safe_to_apply=True,
            triage_message="Solved",
            recommendation="Apply",
            region=np.array([0], dtype=np.int32),
            focus_faces=np.array([0], dtype=np.int32),
            active_bones=(0, 1),
            active_bone_names=("Upper", "Lower"),
            baseline=base_ev,
            best=best_ev,
            best_shares=np.array([[0.18, 0.82]]),
            candidate_weights=cand,
            changed_vertex_count=1,
            evaluations=10,
            elapsed_sec=0.01,
            timed_out=False,
            sensitive_vertices=[0],
            refinement_hits=1,
        )

        diff = build_weights_diff(snap, res)
        self.assertEqual(diff["changed_vertex_count"], 1)
        self.assertTrue(diff["safe_to_apply"])
        self.assertEqual(diff["entries"][0]["vertex"], 0)

        with tempfile.TemporaryDirectory() as tmp:
            p = save_weights_diff(diff, Path(tmp) / "weights.diff")
            loaded = load_weights_diff(p)
            applied, touched_f = apply_diff_to_weights(orig, bone_names, loaded)
            self.assertEqual(touched_f, [0])
            np.testing.assert_allclose(applied, cand, atol=1e-8)

            rolled_back, touched_b = rollback_diff_on_weights(applied, bone_names, loaded)
            self.assertEqual(touched_b, [0])
            np.testing.assert_allclose(rolled_back, orig, atol=1e-8)


if __name__ == "__main__":
    unittest.main()
