r"""Blender 5.1.1 headless end-to-end verification suite.

Run via:
    blender --background --factory-startup --python tests/blender_e2e_test.py
"""

from __future__ import annotations

import json
import math
from pathlib import Path
import os
import sys
import tempfile

import bpy
import numpy as np
from mathutils import Euler, Vector

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import hello_neko_skin_repair as addon
from hello_neko_skin_repair import addon_ui
from hello_neko_skin_repair.auto_diagnose import detect_self_intersections
from hello_neko_skin_repair.scene_adapter import (
    capture_rig_snapshot,
    evaluate_mesh_verts_arm_space,
    read_deform_weights,
)
from hello_neko_skin_repair.simplex_skin import full_lbs_skin


def _clear_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)


def _create_tube_rig(
    name: str,
    bone_defs: list[tuple[str, tuple[float, float, float], tuple[float, float, float], str | None]],
    n_rings: int = 10,
    n_sides: int = 8,
    radius: float = 0.075,
    length: float = 1.0,
    mesh_location=(0.25, -0.15, 0.10),
    mesh_scale=(0.5, 0.5, 0.5),
):
    """Build a real Blender Armature + skinned Tube Mesh with non-trivial object transforms."""
    arm_data = bpy.data.armatures.new(f"{name}_ArmData")
    arm_obj = bpy.data.objects.new(f"{name}_Arm", arm_data)
    bpy.context.collection.objects.link(arm_obj)
    bpy.context.view_layer.objects.active = arm_obj
    bpy.ops.object.mode_set(mode="EDIT")

    edit_bones = {}
    for bname, head, tail, parent_name in bone_defs:
        eb = arm_data.edit_bones.new(bname)
        eb.head = Vector(head)
        eb.tail = Vector(tail)
        eb.use_deform = True
        if parent_name is not None:
            eb.parent = edit_bones[parent_name]
        edit_bones[bname] = eb
    bpy.ops.object.mode_set(mode="OBJECT")

    # Build mesh vertices in Armature local space first, then convert into Mesh local space
    xs = np.linspace(-length * 0.5, length * 0.5, n_rings + 1)
    angles = np.linspace(0.0, 2.0 * math.pi, n_sides, endpoint=False)
    arm_verts = []
    for x in xs:
        for a in angles:
            arm_verts.append((float(x), float(radius * math.cos(a)), float(radius * math.sin(a))))

    faces = []
    for r in range(n_rings):
        for s in range(n_sides):
            sn = (s + 1) % n_sides
            a = r * n_sides + s
            b = r * n_sides + sn
            c = (r + 1) * n_sides + s
            d = (r + 1) * n_sides + sn
            faces.append((a, c, d, b))

    mesh_data = bpy.data.meshes.new(f"{name}_MeshData")
    mesh_obj = bpy.data.objects.new(f"{name}_Mesh", mesh_data)
    bpy.context.collection.objects.link(mesh_obj)
    mesh_obj.location = Vector(mesh_location)
    mesh_obj.scale = Vector(mesh_scale)
    bpy.context.view_layer.update()

    # Transform rest coordinates so world-space geometry sits exactly along the Armature bones
    arm_to_mesh = mesh_obj.matrix_world.inverted() @ arm_obj.matrix_world
    local_verts = [tuple(arm_to_mesh @ Vector(v)) for v in arm_verts]
    mesh_data.from_pydata(local_verts, [], faces)
    mesh_data.update()

    mod = mesh_obj.modifiers.new(name="Armature", type="ARMATURE")
    mod.object = arm_obj
    mod.use_deform_preserve_volume = False

    return arm_obj, mesh_obj, np.asarray(arm_verts, dtype=np.float64)


def _assign_weights(mesh_obj, bone_names: list[str], weight_matrix: np.ndarray):
    for col, bname in enumerate(bone_names):
        vg = mesh_obj.vertex_groups.get(bname) or mesh_obj.vertex_groups.new(name=bname)
        for v_idx in range(weight_matrix.shape[0]):
            val = float(weight_matrix[v_idx, col])
            if val > 1e-8:
                vg.add([v_idx], val, "REPLACE")


def test_1_fbx_style_scaled_2bone_workflow_and_undo():
    print("\n[E2E 1] FBX-style non-unit scaled 2-bone elbow + full operator workflow...")
    _clear_scene()
    arm_obj, mesh_obj, arm_rest = _create_tube_rig(
        "ElbowFBX",
        [
            ("UpperArm", (-0.5, 0.0, 0.0), (0.0, 0.0, 0.0), None),
            ("LowerArm", (0.0, 0.0, 0.0), (0.5, 0.0, 0.0), "UpperArm"),
        ],
        mesh_location=(0.35, -0.20, 0.40),
        mesh_scale=(0.01, 0.01, 0.01),  # Classic FBX 0.01 scale trap!
    )
    t = np.clip((arm_rest[:, 0] + 0.16) / 0.32, 0.0, 1.0)
    w = np.column_stack([1.0 - t, t])
    # Deliberately corrupt 3 inner bend vertices so deep bend self-intersects
    bad = np.flatnonzero((arm_rest[:, 0] > -0.12) & (arm_rest[:, 0] < 0.06) & (arm_rest[:, 2] > 0.03))
    w[bad] = [0.96, 0.04]
    _assign_weights(mesh_obj, ["UpperArm", "LowerArm"], w)

    # Pose LowerArm at -142 deg around Y
    pb = arm_obj.pose.bones["LowerArm"]
    pb.rotation_mode = "XYZ"
    pb.rotation_euler = Euler((0.0, math.radians(-142.0), 0.0), "XYZ")
    bpy.context.view_layer.update()

    # 1) Verify numeric LBS equivalence against Blender depsgraph despite 0.01 FBX scale + translation!
    snap = capture_rig_snapshot(bpy.context.scene, mesh_obj, arm_obj=arm_obj, view_layer=bpy.context.view_layer)
    ours = full_lbs_skin(snap.rest_verts, snap.weights, snap.pose_channels[0])
    deps = bpy.context.evaluated_depsgraph_get()
    bl_verts = evaluate_mesh_verts_arm_space(deps, mesh_obj, arm_obj)
    max_err = float(np.max(np.linalg.norm(ours - bl_verts, axis=1)))
    print(f"  Blender vs numpy LBS max error (with 0.01 scale & offset): {max_err:.3e}")
    assert max_err < 1e-5, f"LBS mismatch: {max_err}"

    # 2) Drive the real Blender Addon Operators end-to-end!
    bpy.context.view_layer.objects.active = mesh_obj
    props = bpy.context.scene.hnsr_props
    props.target_mesh = mesh_obj
    props.pose_mode = "CURRENT"
    props.expand_rings = 1
    props.max_active_bones = 2
    props.random_iterations = 120
    props.time_budget_sec = 8.0

    ret = bpy.ops.hnsr.scan_collisions()
    assert "FINISHED" in ret
    assert props.last_status == "SCANNED_BAD_POSES", props.last_status
    assert mesh_obj.vertex_groups.get(addon_ui.EDITABLE_PREVIEW_VG) is not None

    ret = bpy.ops.hnsr.run_repair()
    assert "FINISHED" in ret
    res = addon_ui._SESSION.result
    assert res is not None
    print(f"  Repair status={res.status} | collisions {res.baseline.total_collisions} -> {res.best.total_collisions} | evals={res.evaluations}")
    assert res.best.total_collisions == 0

    # Side-by-side lossless preview
    orig_bone_names, _, orig_w_before, _, _ = read_deform_weights(mesh_obj, arm_obj)
    ret = bpy.ops.hnsr.preview_side_by_side()
    assert "FINISHED" in ret
    preview_obj = bpy.context.scene.objects.get(addon_ui._SESSION.preview_mesh_name)
    assert preview_obj is not None
    # Verify original mesh was NOT touched by preview
    _, _, orig_w_after_prev, _, _ = read_deform_weights(mesh_obj, arm_obj)
    np.testing.assert_allclose(orig_w_after_prev, orig_w_before, atol=1e-7)

    # Verify preview mesh has 0 BVH collisions in Blender's real depsgraph!
    bpy.context.view_layer.update()
    prev_verts = evaluate_mesh_verts_arm_space(bpy.context.evaluated_depsgraph_get(), preview_obj, arm_obj)
    prev_pairs = detect_self_intersections(prev_verts, snap.triangles, snap.rest_verts, prefer_bvh=True)
    print(f"  Preview copy real Blender BVH collisions: {len(prev_pairs)}")
    assert len(prev_pairs) == 0

    # Export weights.diff
    with tempfile.TemporaryDirectory() as tmp:
        diff_file = Path(tmp) / "elbow.diff"
        ret = bpy.ops.hnsr.export_diff(filepath=str(diff_file))
        assert "FINISHED" in ret
        diff_json = json.loads(diff_file.read_text(encoding="utf-8"))
        assert diff_json["metrics_after"]["total_collisions"] == 0
        assert diff_json["invariants"]["valid"] is True

    # Apply to mesh (allow partial if minor non-risky strain trade-off on synthetic tube)
    props.allow_partial_apply = True
    ret = bpy.ops.hnsr.apply_repair()
    assert "FINISHED" in ret
    bpy.context.view_layer.update()
    applied_verts = evaluate_mesh_verts_arm_space(bpy.context.evaluated_depsgraph_get(), mesh_obj, arm_obj)
    applied_pairs = detect_self_intersections(applied_verts, snap.triangles, snap.rest_verts, prefer_bvh=True)
    assert len(applied_pairs) == 0

    # Lossless rollback via weights.diff operator
    ret = bpy.ops.hnsr.rollback_weights()
    assert "FINISHED" in ret
    _, _, rolled_w, _, _ = read_deform_weights(mesh_obj, arm_obj)
    rollback_err = float(np.max(np.abs(rolled_w - orig_w_before)))
    print(f"  Rollback max weight diff vs original: {rollback_err:.3e}")
    assert rollback_err < 1e-6

    # Clean preview
    preview_name = preview_obj.name
    ret = bpy.ops.hnsr.clean_preview()
    assert "FINISHED" in ret
    assert bpy.context.scene.objects.get(preview_name) is None
    print("  [PASS] E2E 1 passed!")


def test_2_3bone_shoulder_with_lock_group_and_multiframe():
    print("\n[E2E 2] 3-bone shoulder K-simplex + Lock Vertex Group + Multi-Frame sampling...")
    _clear_scene()
    arm_obj, mesh_obj, arm_rest = _create_tube_rig(
        "Shoulder3B",
        [
            ("Spine", (-0.6, 0.0, 0.0), (-0.4, 0.0, 0.0), None),
            ("Clavicle", (-0.4, 0.0, 0.0), (0.0, 0.0, 0.0), "Spine"),
            ("UpperArm", (0.0, 0.0, 0.0), (0.5, 0.0, 0.0), "Clavicle"),
            ("Helper", (-0.05, 0.0, 0.0), (0.20, 0.0, 0.0), "Clavicle"),
        ],
        mesh_location=(0.0, 0.0, 0.0),
        mesh_scale=(1.0, 1.0, 1.0),
    )
    t = np.clip((arm_rest[:, 0] + 0.16) / 0.32, 0.0, 1.0)
    w = np.zeros((len(arm_rest), 4), dtype=np.float64)
    w[:, 0] = 0.10  # Spine constant 10% weight
    w[:, 1] = 0.90 * (1.0 - t) * 0.7
    w[:, 2] = 0.90 * t
    w[:, 3] = 0.90 * (1.0 - t) * 0.3

    fault = np.flatnonzero((arm_rest[:, 0] > -0.12) & (arm_rest[:, 0] < 0.06) & (arm_rest[:, 2] > 0.03))
    w[fault, 1] = 0.86
    w[fault, 2] = 0.02
    w[fault, 3] = 0.02
    _assign_weights(mesh_obj, ["Spine", "Clavicle", "UpperArm", "Helper"], w)

    # Lock a subset of vertices far from the crease and verify zero lock edits
    lock_vg = mesh_obj.vertex_groups.new(name="HNSR_Lock")
    locked_ids = [0, 1, 2, 3, 4, 5, 6, 7]
    lock_vg.add(locked_ids, 1.0, "REPLACE")

    # Keyframe two poses: frame 1 (rest) and frame 10 (raised shoulder)
    scene = bpy.context.scene
    for bname in ("Clavicle", "UpperArm", "Helper"):
        arm_obj.pose.bones[bname].rotation_mode = "XYZ"

    scene.frame_set(1)
    for bname in ("Clavicle", "UpperArm", "Helper"):
        arm_obj.pose.bones[bname].rotation_euler = Euler((0.0, 0.0, 0.0), "XYZ")
        arm_obj.pose.bones[bname].keyframe_insert("rotation_euler", frame=1)

    scene.frame_set(10)
    arm_obj.pose.bones["Clavicle"].rotation_euler = Euler((0.0, math.radians(-15.0), 0.0), "XYZ")
    arm_obj.pose.bones["UpperArm"].rotation_euler = Euler((math.radians(12.0), math.radians(-135.0), 0.0), "XYZ")
    arm_obj.pose.bones["Helper"].rotation_euler = Euler((0.0, math.radians(-60.0), 0.0), "XYZ")
    for bname in ("Clavicle", "UpperArm", "Helper"):
        arm_obj.pose.bones[bname].keyframe_insert("rotation_euler", frame=10)
    scene.frame_set(1)

    bpy.context.view_layer.objects.active = mesh_obj
    props = scene.hnsr_props
    props.target_mesh = mesh_obj
    props.pose_mode = "FRAMES"
    props.frame_spec = "1, 10"
    props.lock_group_name = "HNSR_Lock"
    props.custom_bone_names = "Clavicle, UpperArm, Helper"
    props.random_iterations = 120
    props.time_budget_sec = 8.0

    assert "FINISHED" in bpy.ops.hnsr.scan_collisions()
    assert int(scene.frame_current) == 1, "Frame current must be restored after multi-frame scan!"
    assert "FINISHED" in bpy.ops.hnsr.run_repair()

    res = addon_ui._SESSION.result
    assert res is not None
    print(f"  3-bone status={res.status} | collisions {res.baseline.total_collisions} -> {res.best.total_collisions}")
    assert res.best.total_collisions == 0
    # Spine (column 0) and locked vertices strictly untouched
    np.testing.assert_allclose(res.candidate_weights[:, 0], addon_ui._SESSION.snapshot.weights[:, 0], atol=1e-12)
    np.testing.assert_allclose(
        res.candidate_weights[locked_ids], addon_ui._SESSION.snapshot.weights[locked_ids], atol=1e-12
    )
    print("  [PASS] E2E 2 passed!")


def test_3_infeasible_extreme_bend_refused_by_operator():
    print("\n[E2E 3] Extreme infeasible bend -> operator MUST refuse apply & recommend helper/shapekey...")
    _clear_scene()
    arm_obj, mesh_obj, arm_rest = _create_tube_rig(
        "ExtremeBend",
        [
            ("UpperArm", (-0.5, 0.0, 0.0), (0.0, 0.0, 0.0), None),
            ("LowerArm", (0.0, 0.0, 0.0), (0.5, 0.0, 0.0), "UpperArm"),
        ],
        radius=0.09,
        mesh_location=(0.0, 0.0, 0.0),
        mesh_scale=(1.0, 1.0, 1.0),
    )
    t = np.clip((arm_rest[:, 0] + 0.15) / 0.30, 0.0, 1.0)
    w = np.column_stack([1.0 - t, t])
    _assign_weights(mesh_obj, ["UpperArm", "LowerArm"], w)

    # Lock every vertex except vertex 40 while bending 172 degrees -> impossible to fix with 1 vertex!
    lock_vg = mesh_obj.vertex_groups.new(name="HNSR_Lock")
    lock_ids = [i for i in range(len(arm_rest)) if i != 40]
    lock_vg.add(lock_ids, 1.0, "REPLACE")

    pb = arm_obj.pose.bones["LowerArm"]
    pb.rotation_mode = "XYZ"
    # Note: bone local Y runs along +X bone axis, so local X bends the tube 172 deg back onto itself!
    pb.rotation_euler = Euler((math.radians(172.0), 0.0, 0.0), "XYZ")
    bpy.context.view_layer.update()

    _, _, orig_w, _, _ = read_deform_weights(mesh_obj, arm_obj)
    bpy.context.view_layer.objects.active = mesh_obj
    props = bpy.context.scene.hnsr_props
    props.target_mesh = mesh_obj
    props.pose_mode = "CURRENT"
    props.lock_group_name = "HNSR_Lock"
    props.random_iterations = 30
    props.time_budget_sec = 2.0

    assert "FINISHED" in bpy.ops.hnsr.scan_collisions()
    assert "FINISHED" in bpy.ops.hnsr.run_repair()
    assert props.last_status == "INFEASIBLE_NEED_HELPER_OR_SHAPEKEY", props.last_status
    assert "helper bone" in props.last_recommendation.lower()

    # Apply operator MUST cancel / raise RuntimeError and refuse to touch original mesh
    props.allow_partial_apply = True  # Even with Allow Partial enabled, INFEASIBLE is strictly refused!
    refused = False
    try:
        ret = bpy.ops.hnsr.apply_repair()
        refused = "CANCELLED" in ret
    except RuntimeError as exc:
        refused = "Refused to apply infeasible solution" in str(exc)
    assert refused, "Expected infeasible repair to be strictly refused by apply_repair operator!"
    _, _, after_w, _, _ = read_deform_weights(mesh_obj, arm_obj)
    np.testing.assert_allclose(after_w, orig_w, atol=1e-12)
    print("  [PASS] E2E 3 passed (infeasible case strictly refused & triaged)!")


def main():
    print("=== Registering HelloNeko Local Skin Repair Addon in Blender", bpy.app.version_string, "===")
    addon.register()
    try:
        assert hasattr(bpy.types.Scene, "hnsr_props")
        test_1_fbx_style_scaled_2bone_workflow_and_undo()
        test_2_3bone_shoulder_with_lock_group_and_multiframe()
        test_3_infeasible_extreme_bend_refused_by_operator()
    finally:
        addon.unregister()
        assert not hasattr(bpy.types.Scene, "hnsr_props"), "Clean unregister failed!"
    print("\nALL BLENDER 5.1.1 E2E TESTS PASSED (including clean register/unregister)!")


if __name__ == "__main__":
    main()
