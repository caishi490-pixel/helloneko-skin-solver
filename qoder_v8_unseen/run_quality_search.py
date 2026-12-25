import os
import argparse
import csv
import json
import time
from pathlib import Path

import numpy as np

from repair import (
    candidate_weights,
    load_danica,
    local_collision_pairs,
    deformation_metrics,
    optimize_pair_quality,
    pair_candidate_skin,
    quality_regression,
    skin,
)


EXPECTED_SHA256 = "72fb539e4c83df3f164264fb7d23f6c283f3959b4fddb0acc80d8f3be9a4cf1f"
TRAINING_FLEXION = (
    0, 5, 10, 11, 15, 20, 24, 25, 30, 36, 45,
    55, 66, 73, 80, 90, 98, 105, 108, 112, 120,
)
TRAINING_POSES = [
    (flex, twist)
    for twist in (-45, 0, 45)
    for flex in TRAINING_FLEXION
]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--work", type=Path, default=Path(os.environ.get("HELLONEKO_DANICA_WORK", "./danica_work")))
    parser.add_argument("--output", type=Path, default=Path("results_quality"))
    parser.add_argument("--initial", type=Path, default=Path("results/candidate.npz"))
    parser.add_argument("--iterations", type=int, default=2500)
    parser.add_argument("--seed", type=int, default=20261221)
    args = parser.parse_args()
    started = time.perf_counter()
    args.output.mkdir(parents=True, exist_ok=True)

    data = load_danica(args.work)
    assert data.sha256 == EXPECTED_SHA256
    with np.load(args.initial) as initial:
        region = initial["region"].copy()
        fractions = initial["fractions"].copy()
    result = optimize_pair_quality(
        data, region, TRAINING_POSES,
        seed=args.seed, iterations=args.iterations, initial_fractions=fractions,
    )
    weights = candidate_weights(data, region, result.fractions)
    outside = np.ones(len(weights), dtype=bool)
    outside[region] = False
    assert np.array_equal(weights[outside], data.W[outside])
    assert weights.min() >= 0
    np.testing.assert_allclose(weights.sum(axis=1), 1.0, atol=1e-12)

    np.savez_compressed(
        args.output / "candidate.npz",
        weights=weights,
        region=region,
        fractions=result.fractions,
        active=result.active,
        training_poses=np.array(TRAINING_POSES),
        source_sha256=np.array(data.sha256),
        quality_cost=np.array(result.quality_cost),
        structural_cost=np.array(result.structural_cost),
        structural_cases=np.array(result.structural_cases),
        smoothness=np.array(result.smoothness),
        objective=np.array(result.objective),
    )

    baseline_training_counts = [
        len(local_collision_pairs(data, skin(data, data.W, flex, twist)))
        for flex, twist in TRAINING_POSES
    ]
    training_cases = []
    for index, (flex, twist) in enumerate(TRAINING_POSES):
        training_cases.append({
            "flex": flex,
            "twist": twist,
            "baseline_pairs": baseline_training_counts[index],
            "candidate_pairs": result.counts[index],
            "baseline": result.references[index],
            "candidate": result.metrics[index],
            "regression": quality_regression(result.references[index], result.metrics[index]),
        })

    rows = []
    totals = {}
    worst = {key: 0.0 for key in result.quality}
    regression_counts = {key: 0 for key in result.quality}
    for twist in (-45, 0, 45):
        baseline_total = 0
        candidate_total = 0
        for flex in range(121):
            baseline_vertices = skin(data, data.W, flex, twist)
            candidate_vertices = pair_candidate_skin(
                data, region, result.fractions, flex, twist,
            )
            baseline_pairs = local_collision_pairs(data, baseline_vertices)
            candidate_pairs = local_collision_pairs(data, candidate_vertices)
            baseline = deformation_metrics(data, baseline_vertices)
            candidate = deformation_metrics(data, candidate_vertices)
            regression = quality_regression(baseline, candidate)
            for key, value in regression.items():
                worst[key] = max(worst[key], float(value))
                threshold = 0.005 if key == "angle" else 1e-6
                regression_counts[key] += int(value > threshold)
            baseline_total += len(baseline_pairs)
            candidate_total += len(candidate_pairs)
            rows.append({
                "twist_deg": twist,
                "flex_deg": flex,
                "baseline_pairs": len(baseline_pairs),
                "candidate_pairs": len(candidate_pairs),
                "candidate_face_pairs": json.dumps(candidate_pairs),
                "baseline_min_area": baseline["min_area"],
                "candidate_min_area": candidate["min_area"],
                "baseline_min_stretch": baseline["min_stretch"],
                "candidate_min_stretch": candidate["min_stretch"],
                "baseline_max_stretch": baseline["max_stretch"],
                "candidate_max_stretch": candidate["max_stretch"],
                "baseline_max_angle": baseline["max_angle_change"],
                "candidate_max_angle": candidate["max_angle_change"],
                "baseline_marked": baseline["marked"],
                "candidate_marked": candidate["marked"],
            })
        totals[str(twist)] = {
            "baseline_pairs": baseline_total,
            "candidate_pairs": candidate_total,
        }

    with (args.output / "screening.csv").open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)

    report = {
        "source_sha256": data.sha256,
        "work_directory": str(args.work),
        "initial_candidate": str(args.initial),
        "seed": args.seed,
        "evaluations": result.evaluations,
        "region_size": len(region),
        "active_vertices": int(result.active.sum()),
        "training_poses": TRAINING_POSES,
        "training_baseline_pairs": sum(baseline_training_counts),
        "training_candidate_pairs": result.score,
        "training_candidate_counts": result.counts,
        "training_quality": result.quality,
        "training_quality_cost": result.quality_cost,
        "training_structural_cost": result.structural_cost,
        "training_structural_cases": result.structural_cases,
        "weight_penalty": result.penalty,
        "smoothness": result.smoothness,
        "objective": result.objective,
        "training_cases": training_cases,
        "max_weight_sum_error": float(np.abs(weights.sum(axis=1) - 1).max()),
        "outside_region_changed_values": int(np.count_nonzero(weights[outside] != data.W[outside])),
        "screening_totals": totals,
        "screening_worst_regression": worst,
        "screening_regression_counts": regression_counts,
        "regression_thresholds": {"angle": 0.005, "other": 1e-6},
        "screening_cases": len(rows),
        "elapsed_seconds": time.perf_counter() - started,
        "scope": "Numeric local-elbow collision and deformation screen; not full-mesh or human acceptance.",
    }
    (args.output / "report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8",
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
