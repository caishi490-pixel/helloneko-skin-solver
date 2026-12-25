r"""Real-character Danica verification in Blender 5.1.1 using ONLY the generic addon (ZERO PMX hardcoding).

Loads Danica's real 63,270-vertex skinned Armature + Mesh in Blender, poses her into real
colliding left-elbow poses, and runs the generic plugin end-to-end without passing ANY
hardcoded bone IDs or seed vertices.

Run via:
    blender --background --factory-startup --python tests/blender_danica_real_test.py
"""

from __future__ import annotations

from pathlib import Path
import os
import sys
import time

import bpy
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

DANICA_WORK = Path(os.environ.get("HELLONEKO_DANICA_WORK", "./danica_work"))
sys.path.insert(0, str(DANICA_WORK))

import phase  # Used ONLY to load the real skinned Danica Armature+Mesh and set test poses
import hello_neko_skin_repair as addon
from hello_neko_skin_repair.adaptive_solver import SolverConfig, solve_local_skin_repair
from hello_neko_skin_repair.auto_diagnose import (
    build_editable_region,
    detect_self_intersections,
    diagnose_snapshot_poses,
)
from hello_neko_skin_repair.diff_io import (
    apply_diff_to_mesh,
    build_weights_diff,
    rollback_diff_on_mesh,
    validate_weights_invariants,
)
from hello_neko_skin_repair.scene_adapter import (
    capture_rig_snapshot,
    evaluate_mesh_verts_arm_space,
    read_deform_weights,
)
from hello_neko_skin_repair.simplex_skin import full_lbs_skin


def main():
    t_start = time.perf_counter()
    print("=== Real Danica 63,270-vert Generic Plugin Verification in Blender", bpy.app.version_string, "===")
    addon.register()
    try:
        rig, mesh = phase.setup()
        # Mute PMX constraints cleanly just like blender_verify.py, then keyframe real test poses
        for pb in rig.pose.bones:
            for c in pb.constraints:
                c.mute = True
            pb.matrix_basis = phase.Matrix.Identity(4)

        # Sample Danica's real left-elbow collision onset & sweep poses (73..77 deg, where vertex 13795 triggers!)
        test_poses = [(73, 0), (74, 0), (75, 0), (76, 0), (77, 0)]
        scene = bpy.context.scene
        for f_idx, (flex, twist) in enumerate(test_poses, start=1):
            scene.frame_set(f_idx)
            phase.pose(rig, mesh, flex, twist, True)
            for pb in rig.pose.bones:
                pb.keyframe_insert(data_path="rotation_quaternion", frame=f_idx)
                pb.keyframe_insert(data_path="location", frame=f_idx)
                pb.keyframe_insert(data_path="scale", frame=f_idx)
        scene.frame_set(1)
        bpy.context.view_layer.update()

        # --- Puzzle 1: Generic scene_adapter snapshot (ZERO PMX hardcoding!) ---
        snapshot = capture_rig_snapshot(
            scene,
            mesh,
            arm_obj=rig,
            frames=list(range(1, len(test_poses) + 1)),
            view_layer=bpy.context.view_layer,
        )
        print(
            f"[Puzzle 1] Captured generic snapshot: {len(snapshot.rest_verts)} verts, "
            f"{len(snapshot.triangles)} tris, {len(snapshot.bone_names)} deform bones, "
            f"{snapshot.pose_channels.shape[0]} poses."
        )

        # Verify our generic LBS matches Blender's real depsgraph on Frame 1 to < 1e-4
        scene.frame_set(1)
        bpy.context.view_layer.update()
        ours_f1 = full_lbs_skin(snapshot.rest_verts, snapshot.weights, snapshot.pose_channels[0])
        bl_f1 = evaluate_mesh_verts_arm_space(bpy.context.evaluated_depsgraph_get(), mesh, rig)
        lbs_err = float(np.max(np.linalg.norm(ours_f1 - bl_f1, axis=1)))
        print(f"[Puzzle 1] Generic LBS vs real Blender depsgraph max error (63k verts): {lbs_err:.3e}")
        assert lbs_err < 1e-4, f"Danica LBS mismatch: {lbs_err}"

        # --- Puzzle 3: Auto BVH collision & seed discovery (ZERO hardcoded SEEDS!) ---
        diag = diagnose_snapshot_poses(snapshot, prefer_bvh=True)
        print(
            f"[Puzzle 3] Auto BVH scan found {diag.total_collisions} collision pair(s) across "
            f"poses {diag.bad_pose_indices} | clusters={len(diag.seed_clusters)} | "
            f"auto seeds={len(diag.all_seed_vertices)}: {diag.all_seed_vertices.tolist()}"
        )
        assert diag.total_collisions > 0, "Expected Danica elbow collisions before repair!"
        assert len(diag.seed_clusters) >= 1
        primary_seeds = diag.seed_clusters[0]
        assert 13795 in primary_seeds.tolist(), "Primary collision island should discover vertex 13795 automatically!"

        region, focus_faces = build_editable_region(
            snapshot.triangles,
            len(snapshot.rest_verts),
            primary_seeds,
            expand_rings=1,
            focus_extra_rings=2,
            locked_mask=snapshot.locked_mask,
        )
        print(f"[Puzzle 3] Primary island seeds={len(primary_seeds)} -> editable region: {len(region)} verts | focus_faces: {len(focus_faces)}")

        # --- Puzzle 2 & 4: Generic K-bone simplex + adaptive multiscale solver (ZERO hardcoded bone IDs!) ---
        cfg = SolverConfig(
            random_iterations=200,
            coarse_sweeps=1,
            coarse_step=0.10,
            medium_step=0.02,
            fine_step=0.005,
            time_budget_sec=25.0,
            max_active_bones=2,
            sparsify_solution=True,
        )
        res = solve_local_skin_repair(
            snapshot,
            region=region,
            focus_faces=focus_faces,
            active_bones=None,  # 100% auto-inferred!
            seed_vertices=primary_seeds,
            config=cfg,
            excluded_collision_pairs=diag.rest_ignore_pairs,
        )
        print(
            f"[Puzzle 2&4] Auto bones={res.active_bone_names} | status={res.status} | "
            f"collisions {res.baseline.total_collisions} -> {res.best.total_collisions} | "
            f"struct_reg={res.best.structural_cases} | changed_verts={res.changed_vertex_count} | "
            f"refinement_hits={res.refinement_hits} | elapsed={res.elapsed_sec:.2f}s ({res.evaluations} evals)"
        )
        assert res.best.total_collisions == 0, f"Expected 0 collisions, got {res.best.total_collisions}"
        assert res.best.structural_cases == 0, f"Expected 0 structural regressions, got {res.best.structural_cases}"
        assert res.status == "SOLVED", f"Expected SOLVED, got {res.status}"

        # --- Puzzle 5: Sparse diff invariants, apply to real mesh, full-mesh BVH check, lossless rollback ---
        inv = validate_weights_invariants(
            snapshot.weights, res.candidate_weights, res.region, res.active_bones, snapshot.locked_mask
        )
        assert inv.valid, inv.errors
        diff_payload = build_weights_diff(snapshot, res)
        print(f"[Puzzle 5] Sparse weights.diff entries: {diff_payload['entries']}")
        assert diff_payload["safe_to_apply"] is True

        _, _, orig_w, _, _ = read_deform_weights(mesh, rig)
        written = apply_diff_to_mesh(mesh, rig, diff_payload)
        print(f"[Puzzle 5] Applied sparse diff to {written} vertex/vertices on real Danica mesh.")

        # Independent Blender BVH check: test repaired focus patch against ALL 72,660 triangles of the full mesh!
        for f_idx, (flex, twist) in enumerate(test_poses, start=1):
            scene.frame_set(f_idx)
            bpy.context.view_layer.update()
            deformed = evaluate_mesh_verts_arm_space(bpy.context.evaluated_depsgraph_get(), mesh, rig)
            full_pairs = detect_self_intersections(
                deformed,
                snapshot.triangles,
                snapshot.rest_verts,
                focus_faces=res.focus_faces,
                prefer_bvh=True,
                ignore_pairs=diag.rest_ignore_pairs,
            )
            print(f"  Independent focus-vs-full-mesh (72,660 tris) BVH check frame {f_idx} ({flex}:{twist}): {len(full_pairs)} pair(s)")
            assert len(full_pairs) == 0, f"Residual collision on pose {(flex, twist)}: {full_pairs}"

        # Lossless rollback verification
        restored = rollback_diff_on_mesh(mesh, rig, diff_payload)
        _, _, after_rollback_w, _, _ = read_deform_weights(mesh, rig)
        max_rollback_err = float(np.max(np.abs(after_rollback_w - orig_w)))
        print(f"[Puzzle 5] Rolled back {restored} vertex/vertices | max weight diff vs original: {max_rollback_err:.3e}")
        assert max_rollback_err < 1e-6

        print(f"\nREAL DANICA BLENDER 5.1.1 GENERIC PLUGIN VERIFICATION PASSED in {time.perf_counter() - t_start:.2f}s!")
    finally:
        addon.unregister()


if __name__ == "__main__":
    main()
