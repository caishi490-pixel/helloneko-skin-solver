r"""Blender 5.1.1 Real-Asset Studio v3.0 Gauntlet:
  1. Model 5 — Megurine Luka (巡音ルカ.pmx, 27,607 verts, 196 bones):
     Elbow anti-clipping + L<->R Mirror + Anime Face Smooth Normals + 256x256 Face SDF PNG +
     Smooth Outline Vertex Color + Engine QA Audit + Anatomical Edge-Loop Audit + 3D Joint Loop Guides!
  2. Wild AI Coarse Mesh End-to-End Pipeline — Real 500,000-face Rodin AI GLB (00_raw_reference.glb):
     Raw 500k AI cleanup (weld + debris cull + decimate -> <=12k) -> Cross-Body Auto-Fit & Confidence Bind
     onto Ruanxing Rigged Body -> Stress Pose Anti-Clipping -> Outline VC -> Engine QA PASS!

Run via:
    blender --background --factory-startup --python tests/blender_studio_v3_gauntlet.py
"""

from __future__ import annotations

import json
import math
from pathlib import Path
import os
import sys
import tempfile
import time

import bpy
from mathutils import Euler
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

MMD_DEPS = Path(os.environ.get("HELLONEKO_MMD_DEPS", "./deps"))
MMD_VENDOR = Path(os.environ.get("HELLONEKO_MMD_VENDOR", "./vendor/blender_mmd_tools"))
LUKA_PMX = MMD_VENDOR / "samples" / "pmx" / "巡音ルカ.pmx"
RAW_RODIN_GLB = Path(os.environ.get("HELLONEKO_RAW_RODIN_GLB", "./assets/raw_reference.glb"))
CLEAN_DRESS_BLEND = Path(os.environ.get("HELLONEKO_CLEAN_DRESS_BLEND", "./assets/fitted.blend"))

import hello_neko_skin_repair as addon
from hello_neko_skin_repair import addon_ui
from hello_neko_skin_repair.anime_npr_polish import OUTLINE_COLOR_ATTR
from hello_neko_skin_repair.scene_adapter import read_deform_weights


_MMD_REGISTERED = False


def _ensure_mmd_tools():
    global _MMD_REGISTERED
    if _MMD_REGISTERED:
        return
    for p in (MMD_DEPS, MMD_VENDOR):
        if str(p) not in sys.path:
            sys.path.insert(0, str(p))
    import mmd_tools
    mmd_tools.register()
    _MMD_REGISTERED = True


def test_luka_model5_full_studio_pipeline():
    print("\n=== [MODEL 5] Megurine Luka (巡音ルカ.pmx, 27,607 verts, 196 bones): Full Studio v3.0 Pipeline ===")
    bpy.ops.wm.read_factory_settings(use_empty=True)
    _ensure_mmd_tools()
    bpy.ops.mmd_tools.import_model(filepath=str(LUKA_PMX), types={"MESH", "ARMATURE"}, scale=0.08)

    arm_obj = next(o for o in bpy.context.scene.objects if o.type == "ARMATURE")
    mesh_obj = max((o for o in bpy.context.scene.objects if o.type == "MESH"), key=lambda o: len(o.data.vertices))
    print(f"  Loaded Luka: '{mesh_obj.name}' ({len(mesh_obj.data.vertices):,} verts, {len(arm_obj.data.bones)} bones)")

    for pb in arm_obj.pose.bones:
        for c in pb.constraints:
            c.mute = True
    # Bend Luka's left elbow 110 deg to induce real crease clipping
    pb = arm_obj.pose.bones["ひじ.L"]
    pb.rotation_mode = "XYZ"
    pb.rotation_euler = Euler((math.radians(110.0), 0.0, math.radians(-15.0)), "XYZ")
    bpy.context.view_layer.update()

    bpy.context.view_layer.objects.active = mesh_obj
    props = bpy.context.scene.hnsr_props
    sp = bpy.context.scene.hnsr_studio
    props.target_mesh = mesh_obj
    props.collider_mesh = None
    props.repair_mode = "SELF_ONLY"
    props.pose_mode = "CURRENT"
    props.cluster_mode = "PRIMARY"
    props.max_active_bones = 3
    props.random_iterations = 150
    props.time_budget_sec = 8.0

    # 1) Anti-clipping scan + repair + L<->R mirror
    _, _, orig_w, _, _ = read_deform_weights(mesh_obj, arm_obj)
    assert "FINISHED" in bpy.ops.hnsr.scan_collisions()
    print("  1. Anti-Clip Scan:", props.last_summary)
    if props.last_status == "SCANNED_BAD_POSES":
        assert "FINISHED" in bpy.ops.hnsr.run_repair()
        res = addon_ui._SESSION.result
        assert res is not None
        print(f"     Weight Repair: {props.last_summary} | bones={res.active_bone_names}")
        if res.changed_vertex_count > 0:
            mret = bpy.ops.hnsr.mirror_weights_lr()
            print("     L<->R Mirror:", mret, props.last_summary)
        if res.best.total_collisions > 0:
            assert "FINISHED" in bpy.ops.hnsr.bake_corrective_shapekey()
            print("     Corrective Fallback:", props.last_summary)

    # 2) Anime NPR Polish: Face Smooth Normals + 256x256 Face SDF PNG + Smooth Outline Vertex Color + Engine QA
    assert "FINISHED" in bpy.ops.hnsr.bake_face_normals()
    print("  2. Face Normals:", sp.last_npr_summary)
    assert mesh_obj.data.has_custom_normals

    with tempfile.TemporaryDirectory() as tmp:
        sdf_png = Path(tmp) / "luka_face_sdf.png"
        sp.sdf_resolution = 256
        assert "FINISHED" in bpy.ops.hnsr.export_face_sdf(filepath=str(sdf_png))
        assert sdf_png.is_file() and sdf_png.stat().st_size > 1000
        print(f"     Face SDF PNG: {sp.last_npr_summary} ({sdf_png.stat().st_size:,} bytes)")

    assert "FINISHED" in bpy.ops.hnsr.bake_outline_vcol()
    assert mesh_obj.data.color_attributes.get(OUTLINE_COLOR_ATTR) is not None
    print("     Outline VC:", sp.last_npr_summary)

    assert "FINISHED" in bpy.ops.hnsr.audit_engine_readiness()
    qa_json = json.loads(mesh_obj["hnsr_engine_qa_json"])
    print("  3. Engine QA:", sp.last_npr_summary)
    assert qa_json["has_custom_normals"] is True
    assert qa_json["has_outline_color_attr"] is True

    # 3) Anatomical Edge-Loop Topology Audit & 3D Joint Guide Cage
    assert "FINISHED" in bpy.ops.hnsr.audit_anatomical_topology()
    topo_json = json.loads(mesh_obj["hnsr_topo_audit_json"])
    print("  4. Topology Audit:", sp.last_topo_summary)
    assert len(topo_json["joint_scores"]) > 0

    assert "FINISHED" in bpy.ops.hnsr.create_loop_guides()
    print("     Joint Loop Guides:", sp.last_topo_summary)
    assert bpy.context.scene.objects.get("HNSR_Anatomical_Loop_Guides") is not None
    print("  [PASS] MODEL 5 (Megurine Luka Full Studio v3.0) PASSED!")


def test_wild_500k_rodin_ai_cloth_to_engine_pipeline():
    print("\n=== [WILD AI 500k PIPELINE] Raw Rodin 500,000-face GLB -> Cleanup -> Auto-Fit & Bind -> Anti-Clip -> QA ===")
    bpy.ops.wm.open_mainfile(filepath=str(CLEAN_DRESS_BLEND))
    arm_obj = bpy.data.objects["Armature"]
    body_obj = bpy.data.objects["Body__N00_000_00_Body_00_SKIN"]
    # Remove the old pre-fitted garment so we start from a TRUE WILD 500,000-FACE UNSKINNED AI MESH!
    old_garm = bpy.data.objects.get("Fitted_Garment")
    if old_garm is not None:
        bpy.data.objects.remove(old_garm, do_unlink=True)

    before_objs = set(bpy.context.scene.objects)
    bpy.ops.import_scene.gltf(filepath=str(RAW_RODIN_GLB))
    new_meshes = [o for o in bpy.context.scene.objects if o not in before_objs and o.type == "MESH"]
    assert len(new_meshes) >= 1
    raw_ai_obj = max(new_meshes, key=lambda o: len(o.data.polygons))
    print(f"  Imported Raw Wild AI Mesh: '{raw_ai_obj.name}' ({len(raw_ai_obj.data.vertices):,} verts, {len(raw_ai_obj.data.polygons):,} faces, 0 weights)")
    assert len(raw_ai_obj.vertex_groups) == 0

    bpy.context.view_layer.objects.active = raw_ai_obj
    props = bpy.context.scene.hnsr_props
    sp = bpy.context.scene.hnsr_studio
    props.target_mesh = raw_ai_obj
    props.collider_mesh = body_obj

    # 1) One-click Wild AI Mesh Cleanup (500k -> <= 12k real-time engine budget + weld + debris cull + normals)
    sp.cleanup_target_faces = 12000
    sp.cleanup_min_island_pct = 1.5
    assert "FINISHED" in bpy.ops.hnsr.cleanup_raw_ai()
    print("  1. Wild AI Cleanup:", sp.last_cleanup_summary)
    assert len(raw_ai_obj.data.polygons) <= 13000

    # 2) One-click Cross-Body Auto-Fit & Confidence-Diffused <=4-Bone Binding
    sp.fit_rest_clearance_mm = 3.0
    sp.fit_auto_align_bbox = True
    assert "FINISHED" in bpy.ops.hnsr.autofit_bind_garment()
    print("  2. Auto-Fit & Bind:", sp.last_cleanup_summary)
    assert len(raw_ai_obj.vertex_groups) > 0

    # 3) Pose stress twist + run Dual-Mesh Anti-Clipping Scan & Corrective Shape Key if any poke-through occurs
    arm_obj.pose.bones["J_Bip_C_Chest"].rotation_mode = "XYZ"
    arm_obj.pose.bones["J_Bip_C_Chest"].rotation_euler = Euler((0.0, math.radians(30.0), 0.0), "XYZ")
    bpy.context.view_layer.update()

    props.repair_mode = "INTER_ONLY"
    props.pose_mode = "CURRENT"
    assert "FINISHED" in bpy.ops.hnsr.scan_collisions()
    print("  3. Stress-Pose Dual-Mesh Scan:", props.last_summary)
    if addon_ui._SESSION.inter_diagnosis and addon_ui._SESSION.inter_diagnosis.total_clipping_contacts > 0:
        assert "FINISHED" in bpy.ops.hnsr.bake_corrective_shapekey()
        bake = addon_ui._SESSION.last_corrective
        assert bake is not None
        print("     Anti-Clip Corrective:", props.last_summary)
        assert bake.after_clipping < bake.before_clipping or bake.after_clipping == 0

    # 4) Bake Smooth Outline Vertex Color + Engine QA Audit
    assert "FINISHED" in bpy.ops.hnsr.bake_outline_vcol()
    assert "FINISHED" in bpy.ops.hnsr.audit_engine_readiness()
    qa_json = json.loads(raw_ai_obj["hnsr_engine_qa_json"])
    print("  4. Final Engine QA:", sp.last_npr_summary)
    assert qa_json["verts_over_4_bones"] == 0, f"Expected <=4 bones/vert, got {qa_json['verts_over_4_bones']}"
    assert qa_json["triangle_count"] <= 26000
    assert qa_json["has_outline_color_attr"] is True
    print("  [PASS] WILD 500k RODIN AI CLOTH -> ENGINE-READY CLOSED LOOP PASSED!")


def main():
    t0 = time.perf_counter()
    print("=== HelloNeko Studio v3.0 Blender 5.1.1 Gauntlet ===")
    addon.register()
    try:
        test_luka_model5_full_studio_pipeline()
        test_wild_500k_rodin_ai_cloth_to_engine_pipeline()
    finally:
        addon.unregister()
        assert not hasattr(bpy.types.Scene, "hnsr_props")
        assert not hasattr(bpy.types.Scene, "hnsr_studio")
    print(f"\nALL STUDIO v3.0 REAL-ASSET GAUNTLET TESTS PASSED ({time.perf_counter() - t0:.2f}s)!")


if __name__ == "__main__":
    main()
