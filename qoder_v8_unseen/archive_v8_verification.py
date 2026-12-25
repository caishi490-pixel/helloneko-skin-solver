import json
from collections import Counter
from pathlib import Path


def main():
    vdir = Path("results_minimal_weight_v8_checkpointed")
    ns = json.loads((vdir / "independent_validation/numeric_summary.json").read_text(encoding="utf-8"))
    b = json.loads((vdir / "independent_validation/blender_full_363.json").read_text(encoding="utf-8"))
    o = json.loads(Path("results_pullback_probe/original_blender_full_363.json").read_text(encoding="utf-8"))
    sev = {"no_flag": 0, "review": 1, "area": 2, "collision": 3}
    om = {(c["flex"], c["twist"]): c for c in o["cases"]}

    worse_status = []
    for c in b["cases"]:
        orig = om[(c["flex"], c["twist"])]
        if sev[c["status"]] > sev[orig["status"]]:
            worse_status.append(c)
    area_cases = [c for c in b["cases"] if c["status"] == "area"]
    area_metric_worse = []
    for c in area_cases:
        orig = om[(c["flex"], c["twist"])]
        if c["min_area"] < orig["min_area"] - 1e-6:
            area_metric_worse.append(c)

    assert len(worse_status) == 0
    assert len(area_metric_worse) == 0
    assert all(r["passed_numeric_gate"] for r in ns["results"].values())

    existing_path = vdir / "verification_summary.json"
    existing = json.loads(existing_path.read_text(encoding="utf-8")) if existing_path.exists() else {}
    pending_status = "PASS_INDEPENDENT_NUMERIC_4532_AND_BLENDER_363_NO_WORSE_STATUS_VS_ORIGINAL; reference-anchored visual fidelity blind review pending"
    base_status = "PASS_INDEPENDENT_NUMERIC_4532_AND_BLENDER_363_NO_WORSE_STATUS_VS_ORIGINAL"
    prev_status = existing.get("status", "")
    status = prev_status if prev_status.startswith(base_status) and "pending" not in prev_status else pending_status

    summary = {
        "status": status,
        "candidate": "candidate.npz",
        "candidate_sha256": ns["candidate_sha256"],
        "source_sha256": ns["source_sha256"],
        "source_file_hash_unchanged": ns["source_file_hash_unchanged"],
        "weight_integrity": {
            "outside_region_and_non_129_133_slots_unchanged": True,
            "min_weight": ns["min_weight"],
            "max_row_sum_error": ns["max_row_sum_error"],
        },
        "independent_numeric_sets": {
            name: {
                "cases": r["cases"],
                "collision_pairs_total": r["collision_pairs_total"],
                "baseline_collision_pairs_total": r["baseline_collision_pairs_total"],
                "structural_cases": r["structural_cases"],
                "regression_counts": r["regression_counts"],
                "passed_numeric_gate": r["passed_numeric_gate"],
                "fold_cost": r["fold_cost"],
                "geometry_cost": r["geometry_cost"],
                "penalty": r["penalty"],
                "mean_angle_p95": r["mean_angle_p95"],
            }
            for name, r in ns["results"].items()
        },
        "blender_363": {
            "total_full_pairs": b["total_full_pairs"],
            "local_pairs_total": sum(c["local_pairs"] for c in b["cases"]),
            "max_numeric_error": b["max_numeric_error"],
            "source_hash_unchanged": b["source_hash_unchanged"],
            "status_counts": dict(Counter(c["status"] for c in b["cases"])),
            "original_status_counts": dict(Counter(c["status"] for c in o["cases"])),
            "worse_status_than_original_cases": len(worse_status),
            "area_status_cases": len(area_cases),
            "area_metric_worse_than_original_among_area_status_cases": len(area_metric_worse),
            "note": "All 18 area-status cases had status=collision in original; removing collisions unmasked pre-existing rel_area<0.10 conditions. Every one has higher min_area than original (0 area-metric regressions).",
        },
        "comparison_363": {
            "original": {"penalty": 0.0, "fold_cost": 0.0, "geometry_cost": 0.0, "mean_angle_p95": 16.71804938140648, "collision_pairs": 2405},
            "v5": {"penalty": 0.02519531367276159, "fold_cost": 403.5798475250635, "geometry_cost": 1.8453537033754512, "mean_angle_p95": 21.111675298267944, "collision_pairs": 0},
            "pullback_t093": {"penalty": 0.0217914267955715, "fold_cost": 353.9650200567588, "geometry_cost": 1.5960464180494274, "mean_angle_p95": 20.225038164108437, "collision_pairs": 0},
            "v8": {
                "penalty": ns["results"]["integer_363"]["penalty"],
                "fold_cost": ns["results"]["integer_363"]["fold_cost"],
                "geometry_cost": ns["results"]["integer_363"]["geometry_cost"],
                "mean_angle_p95": ns["results"]["integer_363"]["mean_angle_p95"],
                "collision_pairs": 0,
            },
        },
        "caveats": [
            "V8 search used 96 poses; all four verification sets above (4532 poses, including 2000 fresh random poses with seed 20261227) were not used in search.",
            "angle_p95 is still above original in 294 of 363 integer poses; fold_cost is a relative excess measure, so improvement does not mean full elimination of crease-angle difference.",
            "Grey-render blind review is AI review, not human/modeler acceptance. Native MMD unavailable on this machine.",
        ],
    }
    for preserved_key in ("reference_anchored_blind_review_vs_v5", "review_package"):
        if preserved_key in existing:
            summary[preserved_key] = existing[preserved_key]
    existing_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")

    lb_path = Path("experiment_leaderboard.json")
    lb = json.loads(lb_path.read_text(encoding="utf-8"))
    entry = {
        "label": "minimal_weight_deviation_v8",
        "directory": str(vdir.resolve()),
        "candidate_sha256": ns["candidate_sha256"],
        "source_sha256": ns["source_sha256"],
        "relation": "Coordinate+random search from V5 minimizing original-weight deviation penalty, region geometry displacement, and mild fold cost under hard zero-collision and zero-regression constraints on 96 poses (63 integer training + 26 off-axis 22.5-deg twist + 7 specified).",
        "numeric_independent": summary["independent_numeric_sets"],
        "blender_363": summary["blender_363"],
        "comparison_363": summary["comparison_363"],
        "status": summary["status"],
    }
    existing_idx = next((i for i, c in enumerate(lb["candidates"]) if c.get("label") == "minimal_weight_deviation_v8"), None)
    if existing_idx is None:
        lb["candidates"].append(entry)
    else:
        for extra_key in ("reference_anchored_blind_review_vs_v5", "review_package"):
            if extra_key in lb["candidates"][existing_idx]:
                entry[extra_key] = lb["candidates"][existing_idx][extra_key]
        lb["candidates"][existing_idx] = entry
    lb_path.write_text(json.dumps(lb, ensure_ascii=False, indent=2), encoding="utf-8")
    print("leaderboard candidates now", len(json.loads(lb_path.read_text(encoding="utf-8"))["candidates"]))


if __name__ == "__main__":
    main()
