import os
import argparse
import hashlib
import importlib.util
import json
import time
from pathlib import Path

import numpy as np

from repair import (
    bone_weight,
    deformation_metrics,
    fraction_smoothness,
    load_danica,
    local_collision_pairs,
    quality_regression,
    skin,
)


QUALITY_KEYS = ("area", "compression", "stretch", "angle", "marked")
THRESHOLDS = {"area": 1e-6, "compression": 1e-6, "stretch": 1e-6, "angle": 0.005, "marked": 1e-6}


def pose_sets():
    half = [float(value) for value in np.arange(0, 120.01, 0.5)]
    sets = {
        "integer_363": [(float(flex), float(twist)) for twist in (-45, 0, 45) for flex in range(121)],
        "dense_1205": [(flex, float(twist)) for twist in (-45, -22.5, 0, 22.5, 45) for flex in half],
        "independent_offaxis_964": [(flex, float(twist)) for twist in (-40, -20, 20, 40) for flex in half],
    }
    rng = np.random.default_rng(20261227)
    random_poses = []
    seen = set()
    while len(random_poses) < 2000:
        pose = (round(float(rng.uniform(0, 120)), 6), round(float(rng.uniform(-45, 45)), 6))
        if pose not in seen:
            seen.add(pose)
            random_poses.append(pose)
    sets["fresh_random_2000_seed_20261227"] = random_poses
    return sets


def check_weight_integrity(data, weights, region):
    assert weights.shape == data.W.shape
    assert len(np.unique(region)) == len(region)
    assert region.min() >= 0 and region.max() < len(weights)
    assert np.isfinite(weights).all()
    assert weights.min() >= 0
    assert float(np.abs(weights.sum(axis=1) - 1).max()) < 1e-5
    outside = np.ones(len(weights), dtype=bool)
    outside[region] = False
    assert np.array_equal(weights[outside], data.W[outside])
    region_weights = weights[region]
    original_region = data.W[region]
    allowed_slots = (data.I[region] == 129) | (data.I[region] == 133)
    assert np.array_equal(region_weights[~allowed_slots], original_region[~allowed_slots])


def screen_poses(data, weights, region, poses):
    started = time.perf_counter()
    collision_pairs_total = 0
    baseline_collision_pairs_total = 0
    collision_case_count = 0
    regression_counts = {key: 0 for key in QUALITY_KEYS}
    regression_sums = {key: 0.0 for key in QUALITY_KEYS}
    worst_regression = {key: {"value": 0.0, "flex": None, "twist": None} for key in QUALITY_KEYS}
    structural_cases = 0
    angle_p95_worse_case_count = 0
    sharp_edges_worse_case_count = 0
    max_angle_p95_excess = (0.0, None, None)
    fold_cost = 0.0
    geometry_cost = 0.0
    angle_p95_sum = 0.0

    for flex, twist in poses:
        baseline = skin(data, data.W, flex, twist)
        reference = deformation_metrics(data, baseline)
        vertices = skin(data, weights, flex, twist)
        current = deformation_metrics(data, vertices)
        collisions = len(local_collision_pairs(data, vertices))
        baseline_collisions = len(local_collision_pairs(data, baseline))
        collision_pairs_total += collisions
        baseline_collision_pairs_total += baseline_collisions
        collision_case_count += int(collisions > 0)

        regression = quality_regression(reference, current)
        pose_structural = False
        for key in QUALITY_KEYS:
            value = regression[key]
            regression_sums[key] += value
            if value > THRESHOLDS[key]:
                regression_counts[key] += 1
            if value > worst_regression[key]["value"]:
                worst_regression[key] = {"value": float(value), "flex": float(flex), "twist": float(twist)}
            if key != "marked" and value > THRESHOLDS[key]:
                pose_structural = True
        structural_cases += int(pose_structural)

        p95_excess = current["angle_p95"] - reference["angle_p95"]
        angle_p95_worse_case_count += int(p95_excess > 1e-6)
        sharp_edges_worse_case_count += int(current["sharp_edges"] > reference["sharp_edges"])
        if p95_excess > max_angle_p95_excess[0]:
            max_angle_p95_excess = (float(p95_excess), float(flex), float(twist))

        displacement = vertices[region] - baseline[region]
        geometry_cost += float(np.mean((displacement * displacement).sum(axis=1)))
        for key in ("angle_p95", "angle_mean", "angle_p90"):
            scale = max(reference[key], 5.0 if key != "angle_mean" else 1.0)
            fold_cost += max(0.0, current[key] - reference[key]) / scale
        fold_cost += max(0, current["sharp_edges"] - reference["sharp_edges"]) * 0.05
        angle_p95_sum += current["angle_p95"]

    pair = bone_weight(data, 129)[region] + bone_weight(data, 133)[region]
    lower = bone_weight(data, 133)[region]
    original = np.divide(lower, pair, out=np.zeros_like(pair), where=pair > 1e-10)
    cand_w133 = (weights[region] * (data.I[region] == 133)).sum(axis=1)
    cand_w129 = (weights[region] * (data.I[region] == 129)).sum(axis=1)
    cand_pair = cand_w129 + cand_w133
    candidate_fractions = np.divide(cand_w133, cand_pair, out=np.zeros_like(cand_pair), where=cand_pair > 1e-10)
    penalty = float(np.mean((pair * (candidate_fractions - original)) ** 2))

    passed = collision_pairs_total == 0 and all(value == 0 for value in regression_counts.values())
    return {
        "cases": len(poses),
        "collision_pairs_total": collision_pairs_total,
        "baseline_collision_pairs_total": baseline_collision_pairs_total,
        "collision_case_count": collision_case_count,
        "structural_cases": structural_cases,
        "regression_counts": regression_counts,
        "regression_sums": regression_sums,
        "worst_regression": worst_regression,
        "angle_p95_worse_case_count": angle_p95_worse_case_count,
        "sharp_edges_worse_case_count": sharp_edges_worse_case_count,
        "max_angle_p95_excess": list(max_angle_p95_excess),
        "mean_angle_p95": angle_p95_sum / len(poses),
        "fold_cost": fold_cost,
        "geometry_cost": geometry_cost,
        "penalty": penalty,
        "smoothness": fraction_smoothness(data, region, candidate_fractions),
        "regression_thresholds": THRESHOLDS,
        "elapsed_seconds": time.perf_counter() - started,
        "passed_numeric_gate": passed,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--candidate", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--work", type=Path, default=Path(os.environ.get("HELLONEKO_DANICA_WORK", "./danica_work")))
    args = parser.parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=True)

    spec = importlib.util.spec_from_file_location("danica_source_hash_check", args.work / "source.py")
    source_module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(source_module)
    source_hash_before = hashlib.sha256(source_module.SRC.read_bytes()).hexdigest()
    data = load_danica(args.work)
    with np.load(args.candidate) as archive:
        weights = archive["weights"].copy()
        region = archive["region"].copy()
        source_sha256 = str(archive["source_sha256"])
    assert source_sha256 == data.sha256
    check_weight_integrity(data, weights, region)

    results = {}
    for name, poses in pose_sets().items():
        result = screen_poses(data, weights, region, poses)
        results[name] = result
        (args.output_dir / f"{name}.json").write_text(
            json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8",
        )
        print(name, "passed", result["passed_numeric_gate"], "collisions", result["collision_pairs_total"], "reg", result["regression_counts"], "fold", round(result["fold_cost"], 3), "geom", round(result["geometry_cost"], 4), flush=True)

    source_hash_after = hashlib.sha256(source_module.SRC.read_bytes()).hexdigest()
    assert source_hash_before == source_sha256 == source_hash_after
    summary = {
        "candidate_file": str(args.candidate.resolve()),
        "candidate_sha256": hashlib.sha256(args.candidate.read_bytes()).hexdigest(),
        "source_sha256": source_sha256,
        "data_source_sha256_matches": source_sha256 == data.sha256,
        "source_file_hash_unchanged": source_hash_before == source_hash_after,
        "weights_shape": list(weights.shape),
        "region_size": int(len(region)),
        "min_weight": float(weights.min()),
        "max_row_sum_error": float(np.abs(weights.sum(axis=1) - 1).max()),
        "outside_region_and_other_slots_unchanged": True,
        "results": results,
        "all_numeric_gates_passed": all(item["passed_numeric_gate"] for item in results.values()),
        "scope": "Independent numeric local screen on fixed and fresh-random pose sets; not full-mesh Blender, continuous motion, native MMD, or visual/human acceptance.",
    }
    (args.output_dir / "numeric_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8",
    )
    print("ALL_NUMERIC_GATES_PASSED", summary["all_numeric_gates_passed"], flush=True)


if __name__ == "__main__":
    main()
