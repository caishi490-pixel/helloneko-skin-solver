import os
"""Open saved before_after.blend in a fresh Blender process and verify rollback, round-trip, and modifier liveness.

Usage: blender -b --factory-startup --disable-autoexec --python-exit-code 1 <blend> --python verify_saved_v8_blend.py -- ...
Never saves the .blend; asserts file SHA-256 on disk is unchanged at the end.
"""
import hashlib
import json
import sys
from pathlib import Path

import bpy
import numpy as np

WORK = Path(os.environ.get("HELLONEKO_DANICA_WORK", "./danica_work"))
sys.path.insert(0, str(WORK))
import pose  # noqa: E402
from source import SRC  # noqa: E402


def sha256_file(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def bone_group_array(mesh, group_name):
    gidx = mesh.vertex_groups[group_name].index
    arr = np.zeros(len(mesh.data.vertices), dtype=float)
    for v in mesh.data.vertices:
        for g in v.groups:
            if g.group == gidx:
                arr[v.index] = g.weight
    return arr


def read_evaluated_coords(mesh):
    dg = bpy.context.evaluated_depsgraph_get()
    ev = mesh.evaluated_get(dg)
    arr = np.empty(len(mesh.data.vertices) * 3, dtype=np.float32)
    ev.data.vertices.foreach_get("co", arr)
    return arr.reshape(-1, 3).astype(float)


def run_embedded(text_name):
    code = bpy.data.texts[text_name].as_string()
    exec(compile(code, text_name, "exec"), {"__name__": "__main__"})
    bpy.context.view_layer.update()


def main():
    argv = sys.argv[sys.argv.index("--") + 1:]
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--blend", type=Path, required=True)
    ap.add_argument("--npz", type=Path, required=True)
    ap.add_argument("--build-report", type=Path, required=True)
    ap.add_argument("--report", type=Path, required=True)
    args = ap.parse_args(argv)
    args.blend = args.blend.resolve()

    assert Path(bpy.data.filepath).resolve() == args.blend, f"Loaded blend is {bpy.data.filepath}, expected {args.blend}"
    blend_sha_before = sha256_file(args.blend)
    build = json.loads(args.build_report.read_text(encoding="utf-8"))
    assert blend_sha_before == build["blend_sha256"]

    with np.load(args.npz) as z:
        weights = z["weights"].copy()
        source_sha = str(z["source_sha256"])
    assert source_sha == pose.a.sha == hashlib.sha256(Path(SRC).read_bytes()).hexdigest()

    rig = bpy.data.objects[build["rig_object"]]
    mesh = bpy.data.objects[build["mesh_object"]]
    assert rig.type == "ARMATURE" and mesh.type == "MESH"
    arm_mods = [m for m in mesh.modifiers if m.type == "ARMATURE"]
    assert arm_mods and all(m.object == rig and m.show_viewport for m in arm_mods)
    assert len(mesh.data.vertices) == 63270 and len(mesh.data.polygons) == 72660

    b129, b133 = build["bone_129_vertex_group"], build["bone_133_vertex_group"]
    r129, r133 = build["rollback_groups"]
    v129, v133 = build["v8_store_groups"]
    bone_names = {b.name for b in rig.data.bones}
    for g in (b129, b133, r129, r133, v129, v133):
        assert g in mesh.vertex_groups, f"Missing vertex group {g}"
    for g in (r129, r133, v129, v133):
        assert g not in bone_names, f"Backup group {g} matches a bone and would deform mesh!"

    for t in ("ROLLBACK_to_original.py", "APPLY_V8_candidate.py", "POSE_PRESETS.py", "README_建模师必读.txt"):
        assert t in bpy.data.texts, f"Missing embedded text {t}"
    assert mesh.get("last_weight_state") == "v8"

    w129_o = (pose.W * (pose.I == 129)).sum(axis=1)
    w133_o = (pose.W * (pose.I == 133)).sum(axis=1)
    w129_v8 = (weights * (pose.I == 129)).sum(axis=1)
    w133_v8 = (weights * (pose.I == 133)).sum(axis=1)

    # 1. Initial state opened from disk must carry V8 weights.
    init_err_129 = float(np.max(np.abs(bone_group_array(mesh, b129) - w129_v8)))
    init_err_133 = float(np.max(np.abs(bone_group_array(mesh, b133) - w133_v8)))
    assert init_err_129 < 1e-6 and init_err_133 < 1e-6

    # 2. Armature modifier liveness at a strong pose: disabling ARMATURE modifier restores rest coordinates.
    pose.pose(rig, mesh, 120, 45, True)
    live_120_45 = read_evaluated_coords(mesh)
    for m in arm_mods:
        m.show_viewport = False
    bpy.context.view_layer.update()
    without_armature = read_evaluated_coords(mesh)
    for m in arm_mods:
        m.show_viewport = True
    bpy.context.view_layer.update()
    with_armature_again = read_evaluated_coords(mesh)
    rest_diff_when_modifier_disabled = float(np.max(np.abs(without_armature - pose.P)))
    restore_diff_when_modifier_reenabled = float(np.max(np.abs(with_armature_again - live_120_45)))
    deformed_travel = float(np.linalg.norm(live_120_45 - pose.P, axis=1).max())
    assert rest_diff_when_modifier_disabled < 1e-4, rest_diff_when_modifier_disabled
    assert restore_diff_when_modifier_reenabled < 1e-6, restore_diff_when_modifier_reenabled
    assert deformed_travel > 0.1, deformed_travel

    poses = [(66.5, -33.5), (120.0, 45.0), (120.0, -45.0), (104.5, -45.0)]
    v8_poses, v8_skin_errs = {}, {}
    for f, t in poses:
        verts, _ = pose.pose(rig, mesh, f, t, True)
        v8_poses[(f, t)] = verts
        err = float(np.max(np.linalg.norm(verts - pose.skin(pose.direct(f, t), weights), axis=1)))
        v8_skin_errs[f"{f}:{t}"] = err
        assert err < 1e-4, (f, t, err)

    # 3. Rollback embedded script (twice for idempotency) -> exact original weights on all vertices.
    run_embedded("ROLLBACK_to_original.py")
    rb1_err_129 = float(np.max(np.abs(bone_group_array(mesh, b129) - w129_o)))
    rb1_err_133 = float(np.max(np.abs(bone_group_array(mesh, b133) - w133_o)))
    run_embedded("ROLLBACK_to_original.py")
    rb2_err_129 = float(np.max(np.abs(bone_group_array(mesh, b129) - w129_o)))
    rb2_err_133 = float(np.max(np.abs(bone_group_array(mesh, b133) - w133_o)))
    assert max(rb1_err_129, rb1_err_133, rb2_err_129, rb2_err_133) < 1e-6
    assert mesh.get("last_weight_state") == "original"
    assert np.max(np.abs(bone_group_array(mesh, r129) - w129_o)) < 1e-6
    assert np.max(np.abs(bone_group_array(mesh, r133) - w133_o)) < 1e-6

    rb_poses, rb_skin_errs, rb_vs_v8_max_delta = {}, {}, {}
    for f, t in poses:
        verts, _ = pose.pose(rig, mesh, f, t, True)
        rb_poses[(f, t)] = verts
        err = float(np.max(np.linalg.norm(verts - pose.skin(pose.direct(f, t), pose.W), axis=1)))
        rb_skin_errs[f"{f}:{t}"] = err
        rb_vs_v8_max_delta[f"{f}:{t}"] = float(np.max(np.linalg.norm(verts - v8_poses[(f, t)], axis=1)))
        assert err < 1e-4, ("rollback LBS mismatch", f, t, err)
        assert rb_vs_v8_max_delta[f"{f}:{t}"] > 1e-3, ("rollback did not change deformed elbow", f, t)

    # 4. Switch back to V8 embedded script -> bit-close round trip to previous V8 mesh.
    run_embedded("APPLY_V8_candidate.py")
    back_err_129 = float(np.max(np.abs(bone_group_array(mesh, b129) - w129_v8)))
    back_err_133 = float(np.max(np.abs(bone_group_array(mesh, b133) - w133_v8)))
    assert max(back_err_129, back_err_133) < 1e-6
    assert mesh.get("last_weight_state") == "v8"
    roundtrip_max_vertex_delta = 0.0
    for f, t in poses:
        verts, _ = pose.pose(rig, mesh, f, t, True)
        d = float(np.max(np.abs(verts - v8_poses[(f, t)])))
        roundtrip_max_vertex_delta = max(roundtrip_max_vertex_delta, d)
    assert roundtrip_max_vertex_delta < 1e-6, roundtrip_max_vertex_delta

    # 5. Pose preset script from Scene custom properties (uses live V8 weights currently applied).
    scene = bpy.context.scene
    scene["pose_flex"] = 120.0
    scene["pose_twist"] = 45.0
    run_embedded("POSE_PRESETS.py")
    preset_verts = read_evaluated_coords(mesh)
    preset_120_45_err = float(np.max(np.linalg.norm(preset_verts - pose.skin(pose.direct(120, 45), weights), axis=1)))
    assert preset_120_45_err < 1e-4, preset_120_45_err

    scene["pose_flex"] = 0.0
    scene["pose_twist"] = 0.0
    run_embedded("POSE_PRESETS.py")
    preset_rest_verts = read_evaluated_coords(mesh)
    preset_rest_err = float(np.max(np.abs(preset_rest_verts - pose.P)))
    assert preset_rest_err < 1e-4, preset_rest_err

    orig_sha_after = hashlib.sha256(Path(SRC).read_bytes()).hexdigest()
    blend_sha_after = sha256_file(args.blend)
    assert orig_sha_after == source_sha and blend_sha_after == blend_sha_before

    result = {
        "passed": True,
        "opened_from_disk_path": str(args.blend),
        "opened_blend_sha256": blend_sha_before,
        "blend_file_sha256_unchanged_by_verification": blend_sha_after == blend_sha_before,
        "original_pmx_sha256_unchanged": orig_sha_after == source_sha,
        "blender_version": bpy.app.version_string,
        "initial_live_weights_v8_max_error": max(init_err_129, init_err_133),
        "armature_modifier_liveness": {
            "max_coord_diff_from_rest_when_modifier_disabled": rest_diff_when_modifier_disabled,
            "max_coord_diff_when_reenabled_vs_before": restore_diff_when_modifier_reenabled,
            "deformed_max_displacement_from_rest_at_120_45": deformed_travel,
        },
        "v8_live_deformation_vs_numpy_lbs_max_error_per_pose": v8_skin_errs,
        "rollback_script_max_group_weight_error_vs_original_all_vertices": max(rb1_err_129, rb1_err_133),
        "rollback_script_idempotent_second_run_error": max(rb2_err_129, rb2_err_133),
        "rollback_deformed_mesh_vs_original_numpy_lbs_max_error_per_pose": rb_skin_errs,
        "rollback_vs_v8_deformed_max_vertex_difference_per_pose": rb_vs_v8_max_delta,
        "reapply_v8_group_weight_max_error": max(back_err_129, back_err_133),
        "reapply_v8_deformed_roundtrip_max_vertex_delta": roundtrip_max_vertex_delta,
        "pose_presets_script_max_error": {"at_120_45_vs_numpy_lbs": preset_120_45_err, "at_0_0_vs_rest": preset_rest_err},
        "scope": "Verifies .blend rig/modifier/vertex-group integrity and embedded weight rollback/apply scripts on discrete test poses; not native MMD runtime or human/modeler acceptance.",
    }
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print("VERIFY_SAVED_BLEND_OK", json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
