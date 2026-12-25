import os
import csv
import difflib
import hashlib
import json
from pathlib import Path

import numpy as np

from pmx_weight_patch import patch_pmx_weights
from repair import bone_weight, load_danica
from validate_candidate_numeric import check_weight_integrity
from verify_pmx_copy import DEFAULT_ORIGINAL_PMX, verify_pmx_pair

WORK = Path(os.environ.get("HELLONEKO_DANICA_WORK", "./danica_work"))
V8_DIR = Path("results_minimal_weight_v8_checkpointed")
PACKAGE_DIR = V8_DIR / "review_package"


def sha256_file(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    assert not PACKAGE_DIR.exists(), f"Refusing to overwrite existing package dir: {PACKAGE_DIR}"
    PACKAGE_DIR.mkdir(parents=True)
    rollback_dir = PACKAGE_DIR / "rollback_check"
    rollback_dir.mkdir()

    orig_sha_before = sha256_file(DEFAULT_ORIGINAL_PMX)
    data = load_danica(WORK)
    assert data.sha256 == orig_sha_before

    with np.load(V8_DIR / "candidate.npz") as z:
        weights = z["weights"].copy()
        region = z["region"].copy()
        source_sha = str(z["source_sha256"])
    assert source_sha == data.sha256
    check_weight_integrity(data, weights, region)

    w129_orig = bone_weight(data, 129)
    w133_orig = bone_weight(data, 133)
    pair_orig = w129_orig + w133_orig
    active = sorted(int(i) for i in region if pair_orig[i] > 1e-10 and np.any(data.I[i] == 129) and np.any(data.I[i] == 133))
    assert len(active) == 20

    changed_mask_vs_orig = np.any(weights != data.W, axis=1)
    changed_vertices_vs_orig = sorted(int(i) for i in np.flatnonzero(changed_mask_vs_orig))
    assert set(changed_vertices_vs_orig).issubset(set(active)), set(changed_vertices_vs_orig) - set(active)

    candidate_pmx = PACKAGE_DIR / "Danica_ElbowV8_Candidate.pmx"
    patch_info = patch_pmx_weights(
        DEFAULT_ORIGINAL_PMX,
        candidate_pmx,
        weights,
        expected_sha256=data.sha256,
        work_dir=WORK,
    )

    cross = verify_pmx_pair(
        candidate_pmx,
        original_path=DEFAULT_ORIGINAL_PMX,
        allowed_changed_vertices=active,
        expected_candidate_sha256=patch_info.output_sha256,
        expected_original_sha256=data.sha256,
        scope="Independent parser integrity check on V8 review-package PMX copy; not native MMD runtime or human/modeler acceptance.",
    )
    assert cross["passed"] and cross["changed_vertices_within_allowed"], cross
    assert cross["changed_vertex_indices"] == changed_vertices_vs_orig
    (PACKAGE_DIR / "pmx_cross_parser_check.json").write_text(json.dumps(cross, ensure_ascii=False, indent=2), encoding="utf-8")

    rolled_pmx = rollback_dir / "RolledBack_PMX_byte_identical_to_original.pmx"
    rb_info = patch_pmx_weights(
        candidate_pmx,
        rolled_pmx,
        data.W,
        expected_sha256=patch_info.output_sha256,
        work_dir=WORK,
    )
    byte_identical = rolled_pmx.read_bytes() == DEFAULT_ORIGINAL_PMX.read_bytes()
    assert byte_identical and rb_info.output_sha256 == orig_sha_before
    rb_cross = verify_pmx_pair(
        rolled_pmx,
        original_path=DEFAULT_ORIGINAL_PMX,
        expected_candidate_sha256=orig_sha_before,
        expected_original_sha256=data.sha256,
        scope="Rollback verification: applying original weights back onto V8 PMX copy must reproduce original PMX byte-for-byte.",
    )
    assert rb_cross["passed"] and rb_cross["changed_vertices"] == 0 and rb_cross["max_weight_difference_vs_original"] == 0.0
    rollback_record = {
        "method": "Apply original slot-aligned weights data.W onto V8 candidate PMX copy via patch_pmx_weights; compare raw bytes and SHA256 against original PMX on disk.",
        "original_sha256": orig_sha_before,
        "v8_candidate_pmx_sha256": patch_info.output_sha256,
        "rolled_back_pmx_sha256": rb_info.output_sha256,
        "byte_identical_to_original": byte_identical,
        "rolled_back_changed_vertices_vs_original": rb_cross["changed_vertices"],
        "rolled_back_max_weight_difference_vs_original": rb_cross["max_weight_difference_vs_original"],
        "rolled_back_file": str(rolled_pmx.resolve()),
        "distribution_note": "Local rollback verification artifact only. Model may not be redistributed; delete rolled_back PMX copy if packaging for external transfer.",
    }
    (rollback_dir / "rollback_byte_identity.json").write_text(json.dumps(rollback_record, ensure_ascii=False, indent=2), encoding="utf-8")

    def row_lines(w_arr):
        return [
            f"{i:05d},bones={','.join(str(int(b)) for b in data.I[i])},weights={','.join(f'{float(x):.8f}' for x in w_arr[i])}\n"
            for i in range(len(data.I))
        ]

    diff_lines = list(
        difflib.unified_diff(
            row_lines(data.W),
            row_lines(weights),
            fromfile="original_PM_X (vertex,bone_slots,slot_weights)",
            tofile="V8_candidate (vertex,bone_slots,slot_weights)",
            lineterm="\n",
            n=2,
        )
    )
    diff_text = "".join(diff_lines)
    (PACKAGE_DIR / "weights.diff").write_text(diff_text, encoding="utf-8")
    changed_lines_in_diff = [ln for ln in diff_text.splitlines() if (ln.startswith("+") or ln.startswith("-")) and not ln.startswith(("+++", "---"))]
    changed_vertex_lines = {ln[1:].split(",")[0] for ln in changed_lines_in_diff}
    assert len(changed_vertex_lines) == len(changed_vertices_vs_orig), (len(changed_vertex_lines), len(changed_vertices_vs_orig))

    bone_names = {b["id"]: b["name"] for b in data.bones}
    f133_orig = np.divide(w133_orig, pair_orig, out=np.zeros_like(w133_orig), where=pair_orig > 1e-10)
    w129_v8 = bone_weight_from_weights(data, weights, 129)
    w133_v8 = bone_weight_from_weights(data, weights, 133)
    pair_v8 = w129_v8 + w133_v8
    f133_v8 = np.divide(w133_v8, pair_v8, out=np.zeros_like(w133_v8), where=pair_v8 > 1e-10)

    with (PACKAGE_DIR / "weights_region_slots.csv").open("w", newline="", encoding="utf-8-sig") as f:
        fieldnames = [
            "vertex_index", "slot", "bone_index", "bone_name",
            "original_weight", "v8_weight", "delta_weight",
            "is_129_133_slot", "original_fraction_133", "v8_fraction_133", "changed_vs_original",
        ]
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for v in sorted(int(x) for x in region):
            for slot in range(4):
                b = int(data.I[v, slot])
                ow = float(data.W[v, slot])
                cw = float(weights[v, slot])
                writer.writerow({
                    "vertex_index": v,
                    "slot": slot,
                    "bone_index": b,
                    "bone_name": bone_names.get(b, ""),
                    "original_weight": f"{ow:.12g}",
                    "v8_weight": f"{cw:.12g}",
                    "delta_weight": f"{cw - ow:.12g}",
                    "is_129_133_slot": b in (129, 133),
                    "original_fraction_133": f"{float(f133_orig[v]):.12g}" if pair_orig[v] > 1e-10 else "",
                    "v8_fraction_133": f"{float(f133_v8[v]):.12g}" if pair_v8[v] > 1e-10 else "",
                    "changed_vs_original": ow != cw,
                })

    sev = {"no_flag": 0, "review": 1, "area": 2, "collision": 3}
    b = json.loads((V8_DIR / "independent_validation/blender_full_363.json").read_text(encoding="utf-8"))
    o = json.loads(Path("results_pullback_probe/original_blender_full_363.json").read_text(encoding="utf-8"))
    om = {(c["flex"], c["twist"]): c for c in o["cases"]}
    cm = {(c["flex"], c["twist"]): c for c in b["cases"]}
    assert len(om) == 363 and len(cm) == 363 and set(om) == set(cm)

    worse_status = 0
    with (PACKAGE_DIR / "regression_blender_363.csv").open("w", newline="", encoding="utf-8-sig") as f:
        fieldnames = [
            "flex", "twist",
            "orig_status", "v8_status", "worse_status_than_original", "better_status_than_original",
            "orig_full_pairs", "v8_full_pairs", "orig_local_pairs", "v8_local_pairs",
            "orig_min_area", "v8_min_area", "min_area_delta",
            "orig_min_stretch", "v8_min_stretch", "orig_max_stretch", "v8_max_stretch",
            "orig_max_angle_change", "v8_max_angle_change", "max_angle_change_delta",
            "orig_marked", "v8_marked",
        ]
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for key in sorted(cm):
            oc, cc = om[key], cm[key]
            w = sev[cc["status"]] > sev[oc["status"]]
            worse_status += int(w)
            writer.writerow({
                "flex": cc["flex"], "twist": cc["twist"],
                "orig_status": oc["status"], "v8_status": cc["status"],
                "worse_status_than_original": w,
                "better_status_than_original": sev[cc["status"]] < sev[oc["status"]],
                "orig_full_pairs": oc["full_pairs"], "v8_full_pairs": cc["full_pairs"],
                "orig_local_pairs": oc["local_pairs"], "v8_local_pairs": cc["local_pairs"],
                "orig_min_area": oc["min_area"], "v8_min_area": cc["min_area"], "min_area_delta": cc["min_area"] - oc["min_area"],
                "orig_min_stretch": oc["min_stretch"], "v8_min_stretch": cc["min_stretch"],
                "orig_max_stretch": oc["max_stretch"], "v8_max_stretch": cc["max_stretch"],
                "orig_max_angle_change": oc["max_angle_change"], "v8_max_angle_change": cc["max_angle_change"],
                "max_angle_change_delta": cc["max_angle_change"] - oc["max_angle_change"],
                "orig_marked": oc["marked"], "v8_marked": cc["marked"],
            })
    assert worse_status == 0 and b["total_full_pairs"] == 0

    vs = json.loads((V8_DIR / "verification_summary.json").read_text(encoding="utf-8"))
    with (PACKAGE_DIR / "numeric_gate_summary.csv").open("w", newline="", encoding="utf-8-sig") as f:
        fieldnames = [
            "set_name", "cases", "baseline_collision_pairs_total", "candidate_collision_pairs_total",
            "structural_cases", "reg_area", "reg_compression", "reg_stretch", "reg_angle", "reg_marked",
            "fold_cost", "geometry_cost", "penalty", "mean_angle_p95", "passed_numeric_gate",
        ]
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for name, r in vs["independent_numeric_sets"].items():
            rc = r["regression_counts"]
            writer.writerow({
                "set_name": name, "cases": r["cases"],
                "baseline_collision_pairs_total": r["baseline_collision_pairs_total"],
                "candidate_collision_pairs_total": r["collision_pairs_total"],
                "structural_cases": r["structural_cases"],
                "reg_area": rc["area"], "reg_compression": rc["compression"], "reg_stretch": rc["stretch"],
                "reg_angle": rc["angle"], "reg_marked": rc["marked"],
                "fold_cost": r["fold_cost"], "geometry_cost": r["geometry_cost"], "penalty": r["penalty"],
                "mean_angle_p95": r["mean_angle_p95"], "passed_numeric_gate": r["passed_numeric_gate"],
            })
        assert sum(r["collision_pairs_total"] for r in vs["independent_numeric_sets"].values()) == 0

    orig_sha_after = sha256_file(DEFAULT_ORIGINAL_PMX)
    assert orig_sha_after == orig_sha_before

    manifest = {
        "candidate_pmx": str(candidate_pmx.resolve()),
        "candidate_pmx_sha256": sha256_file(candidate_pmx),
        "candidate_pmx_patch_bytes_changed": patch_info.bytes_changed,
        "original_pmx_sha256_before_and_after": orig_sha_before,
        "original_pmx_untouched": orig_sha_before == orig_sha_after,
        "active_vertices_count": len(active),
        "changed_vertices_vs_original_count": len(changed_vertices_vs_orig),
        "changed_vertex_indices": changed_vertices_vs_orig,
        "cross_parser_passed": cross["passed"],
        "rollback_byte_identical_to_original": byte_identical,
        "weights_diff_changed_vertex_count": len(changed_vertex_lines),
        "blender_363_worse_status_than_original": worse_status,
        "blender_363_v8_total_full_pairs": b["total_full_pairs"],
        "numeric_4532_all_gates_passed": all(r["passed_numeric_gate"] for r in vs["independent_numeric_sets"].values()),
    }
    (PACKAGE_DIR / "package_build_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(manifest, ensure_ascii=False, indent=2))


def bone_weight_from_weights(data, w_arr, bone_id):
    return (w_arr * (data.I == bone_id)).sum(axis=1)


if __name__ == "__main__":
    main()
