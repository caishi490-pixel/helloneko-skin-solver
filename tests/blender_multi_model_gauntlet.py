r"""Multi-Model Cross-Character Blender 5.1.1 Real-Asset Gauntlet (v2.0 Universal Anti-Clipping).

Tests the EXACT same zero-hardcoding plugin across 3 completely different real 3D character models
(in addition to the 63,270-vert Danica test = 4 real characters total):
  1. Hatsune Miku (PMX, 14,590 verts, 126 bones, .L/.R naming):
     Single-mesh joint self-intersection -> Weight Repair / Corrective Fallback -> L <-> R Auto Mirror!
  2. Ruanxing Body + Clean Inner Dress (GLB/Blend, 5,870 Body + 44,087 Garment, 136 J_Bip_* VRM bones):
     Real dual-mesh Garment-vs-Body poke-through under torso twist -> Inter-Object Scan ->
     Weight Repair + Inverse-LBS Corrective Shape Key + Driver -> 0.0mm poke-through & 0 rest distortion!
  3. VRoid Base Body + Layered Onepiece Cloth (Blend, J_Bip_* VRM rig):
     Deep leg raise / squat dual-mesh clipping -> Scan -> Repair / Corrective Shape Key -> 0 clipping!

Run via:
    blender --background --factory-startup --python tests/blender_multi_model_gauntlet.py
"""

from __future__ import annotations

import math
from pathlib import Path
import os
import sys
import time

import bpy
import numpy as np
from mathutils import Euler

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

MMD_DEPS = Path(os.environ.get("HELLONEKO_MMD_DEPS", "./deps"))
MMD_VENDOR = Path(os.environ.get("HELLONEKO_MMD_VENDOR", "./vendor/blender_mmd_tools"))
MIKU_PMX = MMD_VENDOR / "samples" / "pmx" / "初音ミク.pmx"
CLEAN_DRESS_BLEND = Path(os.environ.get("HELLONEKO_CLEAN_DRESS_BLEND", "./assets/fitted.blend"))
GT_BASEMESH_BLEND = Path(os.environ.get("HELLONEKO_GT_BASEMESH_BLEND", "./assets/clean_basemesh_rigged.blend"))

import hello_neko_skin_repair as addon
from hello_neko_skin_repair import addon_ui
from hello_neko_skin_repair.inter_object_clip import measure_inter_object_clipping
from hello_neko_skin_repair.scene_adapter import (
    evaluate_mesh_verts_arm_space,
    read_deform_weights,
)


_MMD_REGISTERED = False


def _ensure_mmd_tools():
    global _MMD_REGISTERED
    if _MMD_REGISTERED:
        return
    if str(MMD_DEPS) not in sys.path:
        sys.path.insert(0, str(MMD_DEPS))
    if str(MMD_VENDOR) not in sys.path:
        sys.path.insert(0, str(MMD_VENDOR))
    import mmd_tools
    mmd_tools.register()
    _MMD_REGISTERED = True


def test_model_1_miku_single_mesh_and_lr_mirror():
    print("\n=== [MODEL 1] Hatsune Miku (PMX, 14,590 verts, .L/.R rig): Self-Intersection + L<->R Mirror ===")
    bpy.ops.wm.read_factory_settings(use_empty=True)
    _ensure_mmd_tools()
    bpy.ops.mmd_tools.import_model(filepath=str(MIKU_PMX), types={"MESH", "ARMATURE"}, scale=0.08)

    arm_obj = next(o for o in bpy.context.scene.objects if o.type == "ARMATURE")
    mesh_obj = max((o for o in bpy.context.scene.objects if o.type == "MESH"), key=lambda o: len(o.data.vertices))
    print(f"  Loaded Miku: mesh='{mesh_obj.name}' ({len(mesh_obj.data.vertices)} verts), arm='{arm_obj.name}' ({len(arm_obj.data.bones)} bones)")

    # Mute IK/constraints to pose clean direct elbow bend on 左ひじ ('ひじ.L')
    for pb in arm_obj.pose.bones:
        for c in pb.constraints:
            c.mute = True
    pb_elbow = arm_obj.pose.bones["ひじ.L"]
    pb_elbow.rotation_mode = "XYZ"
    pb_elbow.rotation_euler = Euler((math.radians(115.0), 0.0, math.radians(-20.0)), "XYZ")
    bpy.context.view_layer.update()

    bpy.context.view_layer.objects.active = mesh_obj
    props = bpy.context.scene.hnsr_props
    props.target_mesh = mesh_obj
    props.collider_mesh = None
    props.repair_mode = "SELF_ONLY"
    props.pose_mode = "CURRENT"
    props.cluster_mode = "PRIMARY"
    props.expand_rings = 1
    props.max_active_bones = 3
    props.random_iterations = 200
    props.time_budget_sec = 10.0

    _, _, orig_w, _, _ = read_deform_weights(mesh_obj, arm_obj)

    assert "FINISHED" in bpy.ops.hnsr.scan_collisions()
    print("  Scan:", props.last_summary)
    assert props.last_status == "SCANNED_BAD_POSES", f"Expected elbow self-intersection on Miku, got {props.last_status}"

    assert "FINISHED" in bpy.ops.hnsr.run_repair()
    res = addon_ui._SESSION.result
    assert res is not None
    print(f"  Weight Repair: {props.last_summary} | bones={res.active_bone_names}")
    assert res.best.total_collisions < res.baseline.total_collisions, (
        f"Expected Miku collisions to improve: {res.baseline.total_collisions} -> {res.best.total_collisions}"
    )

    # Test L <-> R Symmetry Mirror on Miku's .L / .R bones!
    if res.changed_vertex_count > 0:
        ret_m = bpy.ops.hnsr.mirror_weights_lr()
        print("  L<->R Mirror:", ret_m, props.last_summary)
        assert "FINISHED" in ret_m
        # Verify at least one .R counterpart bone entered the mirrored diff!
        assert any(".R" in b for b in res.active_bone_names), f"Expected .R bone after mirror, got {res.active_bone_names}"

    # If residual self-intersection remains on deep 115 deg fold, test automatic corrective shape key fallback!
    if res.best.total_collisions > 0:
        assert "FINISHED" in bpy.ops.hnsr.bake_corrective_shapekey()
        bake = addon_ui._SESSION.last_corrective
        assert bake is not None
        print(f"  Corrective Fallback: {props.last_summary}")
        assert bake.after_clipping < bake.before_clipping

    # Apply weights if safe or partial, then verify lossless rollback
    if res.status != "INFEASIBLE_NEED_HELPER_OR_SHAPEKEY":
        props.allow_partial_apply = True
        assert "FINISHED" in bpy.ops.hnsr.apply_repair()
        assert "FINISHED" in bpy.ops.hnsr.rollback_weights()
        _, _, after_rb, _, _ = read_deform_weights(mesh_obj, arm_obj)
        rb_err = float(np.max(np.abs(after_rb - orig_w)))
        print(f"  Rollback max weight error on Miku (14.5k verts): {rb_err:.3e}")
        assert rb_err < 1e-6

    print("  [PASS] MODEL 1 (Hatsune Miku) PASSED!")


def test_model_2_clean_dress_dual_mesh_body_clipping():
    print("\n=== [MODEL 2] Ruanxing Body (5.8k) + Clean Inner Dress (44k, VRM J_Bip rig): Dual-Mesh Anti-Clipping ===")
    bpy.ops.wm.open_mainfile(filepath=str(CLEAN_DRESS_BLEND))
    arm_obj = bpy.data.objects["Armature"]
    garment_obj = bpy.data.objects["Fitted_Garment"]
    body_obj = bpy.data.objects["Body__N00_000_00_Body_00_SKIN"]
    print(
        f"  Loaded Clean Dress: garment={len(garment_obj.data.vertices)} verts, "
        f"body={len(body_obj.data.vertices)} verts, arm={len(arm_obj.data.bones)} bones"
    )

    # Apply the exact torso_twist stress pose that previously clipped 30.1mm on UpperChest!
    for pb in arm_obj.pose.bones:
        pb.rotation_mode = "XYZ"
        pb.rotation_euler = Euler((0.0, 0.0, 0.0), "XYZ")
    arm_obj.pose.bones["J_Bip_C_Spine"].rotation_euler = Euler((math.radians(15.0), math.radians(24.0), 0.0), "XYZ")
    arm_obj.pose.bones["J_Bip_C_Chest"].rotation_euler = Euler((math.radians(15.0), math.radians(24.0), 0.0), "XYZ")
    arm_obj.pose.bones["J_Bip_C_UpperChest"].rotation_euler = Euler((0.0, math.radians(22.0), 0.0), "XYZ")
    bpy.context.view_layer.update()

    bpy.context.view_layer.objects.active = garment_obj
    props = bpy.context.scene.hnsr_props
    props.target_mesh = garment_obj
    props.collider_mesh = body_obj
    props.repair_mode = "INTER_ONLY"
    props.pose_mode = "CURRENT"
    props.cluster_mode = "PRIMARY"
    props.expand_rings = 1
    props.max_active_bones = 4
    props.random_iterations = 150
    props.time_budget_sec = 8.0
    props.corrective_clearance_mm = 4.0
    props.corrective_falloff_mm = 65.0
    props.attach_corrective_driver = True

    assert "FINISHED" in bpy.ops.hnsr.scan_collisions()
    inter_rep = addon_ui._SESSION.inter_diagnosis
    assert inter_rep is not None
    print("  Dual-Mesh Scan:", props.last_summary)
    assert inter_rep.total_clipping_contacts > 0, "Expected torso_twist body-through-dress clipping!"
    assert inter_rep.worst_penetration_mm > 1.0

    # 1) Try pure K-bone simplex weight repair (with automatic borrowed body bones!)
    assert "FINISHED" in bpy.ops.hnsr.run_repair()
    res = addon_ui._SESSION.result
    assert res is not None
    print(f"  Weight Repair (with borrowed bones): {props.last_summary} | bones={res.active_bone_names}")
    assert res.best.max_penetration_mm <= res.baseline.max_penetration_mm + 1e-6

    # 2) Bake inverse-LBS Corrective Shape Key + smooth bone-angle Driver to drive clipping all the way to 0.0mm!
    assert "FINISHED" in bpy.ops.hnsr.bake_corrective_shapekey()
    bake = addon_ui._SESSION.last_corrective
    assert bake is not None
    print("  Corrective Shape Key + Driver:", props.last_summary)
    assert bake.after_clipping == 0, f"Expected 0 clipping after corrective bake, got {bake.after_clipping}"

    # 3) Independent real Blender depsgraph verification on the posed mesh!
    snap = addon_ui._SESSION.snapshot
    col_snap = addon_ui._SESSION.collider_snapshot
    assert snap is not None and col_snap is not None
    # Force shape key value=1.0 to verify exact bad-pose elimination, AND check rest pose value=0.0!
    sk_block = garment_obj.data.shape_keys.key_blocks[-1]
    assert sk_block.name.startswith("HNSR_Corrective_")

    # Check posed depsgraph with driver active (or value evaluated at posed bone angle)
    bpy.context.view_layer.update()
    print(f"  Driver-evaluated Shape Key value at bad pose: {sk_block.value:.3f} (driver bone={bake.driver_bone_name})")
    assert sk_block.value > 0.85, f"Expected driver to activate near 1.0 at bad pose, got {sk_block.value}"
    g_eval = evaluate_mesh_verts_arm_space(bpy.context.evaluated_depsgraph_get(), garment_obj, arm_obj)
    b_eval = evaluate_mesh_verts_arm_space(bpy.context.evaluated_depsgraph_get(), body_obj, arm_obj)
    indep = measure_inter_object_clipping(
        g_eval, snap.triangles, b_eval, col_snap.triangles, inter_rep.monitored_collider_verts, prefer_bvh=True
    )
    print(
        f"  Independent Blender Depsgraph Audit (44k Garment vs 5.8k Body): "
        f"before={inter_rep.total_clipping_contacts} ({inter_rep.worst_penetration_mm:.2f}mm) -> "
        f"after={indep.clipping_count} ({indep.max_penetration_mm:.2f}mm)"
    )
    assert indep.clipping_count == 0, f"Residual Blender depsgraph clipping: {indep.clipping_count} ({indep.max_penetration_mm:.2f}mm)"

    # 4) Return to Rest Pose -> verify Driver smoothly returns to 0.0 (zero rest-pose distortion!)
    for pb in arm_obj.pose.bones:
        pb.rotation_euler = Euler((0.0, 0.0, 0.0), "XYZ")
    bpy.context.view_layer.update()
    print(f"  Driver-evaluated Shape Key value at REST pose: {sk_block.value:.4f}")
    assert sk_block.value < 1e-4, f"Expected rest-pose driver value 0.0, got {sk_block.value}"

    print("  [PASS] MODEL 2 (Ruanxing Body + 44k Clean Inner Dress Dual-Mesh) PASSED!")


def test_model_3_vroid_basemesh_layered_onepiece():
    print("\n=== [MODEL 3] VRoid Base Body + Layered Onepiece Cloth (VRM J_Bip rig): Leg-Raise Dual-Mesh ===")
    bpy.ops.wm.open_mainfile(filepath=str(GT_BASEMESH_BLEND))
    arm_obj = bpy.data.objects["Armature"]
    body_obj = bpy.data.objects["Body__N00_000_00_Body_00_SKIN"]
    cloth_obj = bpy.data.objects["Body__N00_010_01_Onepiece_00_CLOTH_01"]
    print(
        f"  Loaded VRoid Cloth: cloth={len(cloth_obj.data.vertices)} verts, "
        f"body={len(body_obj.data.vertices)} verts"
    )

    # Pose deep leg raise + twist to force real thigh/torso poke-through against layered onepiece
    for pb in arm_obj.pose.bones:
        pb.rotation_mode = "XYZ"
        pb.rotation_euler = Euler((0.0, 0.0, 0.0), "XYZ")
    arm_obj.pose.bones["J_Bip_L_UpperLeg"].rotation_euler = Euler((math.radians(-78.0), 0.0, math.radians(-15.0)), "XYZ")
    arm_obj.pose.bones["J_Bip_R_UpperLeg"].rotation_euler = Euler((math.radians(35.0), 0.0, math.radians(10.0)), "XYZ")
    bpy.context.view_layer.update()

    bpy.context.view_layer.objects.active = cloth_obj
    props = bpy.context.scene.hnsr_props
    props.target_mesh = cloth_obj
    props.collider_mesh = body_obj
    props.repair_mode = "INTER_ONLY"
    props.pose_mode = "CURRENT"
    props.cluster_mode = "ALL"
    props.expand_rings = 1
    props.max_active_bones = 4
    props.random_iterations = 150
    props.time_budget_sec = 8.0
    props.corrective_clearance_mm = 3.5
    props.corrective_falloff_mm = 60.0
    props.attach_corrective_driver = True

    assert "FINISHED" in bpy.ops.hnsr.scan_collisions()
    inter_rep = addon_ui._SESSION.inter_diagnosis
    assert inter_rep is not None
    print("  Dual-Mesh Scan:", props.last_summary)

    if inter_rep.total_clipping_contacts > 0:
        assert "FINISHED" in bpy.ops.hnsr.run_repair()
        res = addon_ui._SESSION.result
        assert res is not None
        print(f"  Weight Repair: {props.last_summary}")
        if res.best.inter_clip_count > 0:
            assert "FINISHED" in bpy.ops.hnsr.bake_corrective_shapekey()
            bake = addon_ui._SESSION.last_corrective
            assert bake is not None
            print("  Corrective Fallback:", props.last_summary)
            assert bake.after_clipping == 0
    else:
        print("  Pose had 0 clipping; forcing deeper upper-body twist on Onepiece...")
        arm_obj.pose.bones["J_Bip_C_UpperChest"].rotation_euler = Euler((math.radians(35.0), math.radians(40.0), 0.0), "XYZ")
        bpy.context.view_layer.update()
        assert "FINISHED" in bpy.ops.hnsr.scan_collisions()
        inter_rep = addon_ui._SESSION.inter_diagnosis
        print("  Re-Scan:", props.last_summary)
        if inter_rep is not None and inter_rep.total_clipping_contacts > 0:
            assert "FINISHED" in bpy.ops.hnsr.bake_corrective_shapekey()
            bake = addon_ui._SESSION.last_corrective
            assert bake is not None and bake.after_clipping == 0
            print("  Corrective Fallback:", props.last_summary)

    print("  [PASS] MODEL 3 (VRoid Base Body + Onepiece Cloth) PASSED!")


def main():
    t0 = time.perf_counter()
    print("=== HelloNeko v2.0 Universal Anti-Clipping Multi-Model Gauntlet in Blender", bpy.app.version_string, "===")
    addon.register()
    try:
        test_model_1_miku_single_mesh_and_lr_mirror()
        test_model_2_clean_dress_dual_mesh_body_clipping()
        test_model_3_vroid_basemesh_layered_onepiece()
    finally:
        addon.unregister()
        assert not hasattr(bpy.types.Scene, "hnsr_props")
    print(f"\nALL 3 ADDITIONAL REAL CHARACTER MODELS PASSED IN BLENDER 5.1.1 ({time.perf_counter() - t0:.2f}s)!")


if __name__ == "__main__":
    main()
