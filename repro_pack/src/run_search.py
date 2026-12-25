import os
import argparse
import csv
import json
import time
from pathlib import Path

import numpy as np

from repair import (
    candidate_weights,
    editable_region,
    load_danica,
    local_collision_pairs,
    optimize_pair,
    pair_candidate_skin,
    skin,
)


EXPECTED_SHA256 = "72fb539e4c83df3f164264fb7d23f6c283f3959b4fdDB0acc80d8f3be9a4cf1f".lower()
SEEDS = np.array([
    13764, 13744, 13719, 13793, 13765,
    13763, 13794, 13791, 13766, 13755,
])
TRAINING_POSES = [
    (73, 0),
    (90, -45), (90, 0), (90, 45),
    (120, -45), (120, 0), (120, 45),
]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--work", type=Path, default=Path(os.environ.get("HELLONEKO_DANICA_WORK", "./danica_work")))
    parser.add_argument("--output", type=Path, default=Path("results"))
    parser.add_argument("--iterations", type=int, default=2500)
    parser.add_argument("--seed", type=int, default=20261221)
    args = parser.parse_args()
    started = time.perf_counter()
    args.output.mkdir(parents=True, exist_ok=True)

    data = load_danica(args.work)
    assert data.sha256 == EXPECTED_SHA256
    region = editable_region(data.F, data.patch, SEEDS)
    result = optimize_pair(
        data, region, TRAINING_POSES,
        seed=args.seed, iterations=args.iterations,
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
        seeds=SEEDS,
        training_poses=np.array(TRAINING_POSES),
        source_sha256=np.array(data.sha256),
    )

    rows = []
    totals = {}
    for twist in (-45, 0, 45):
        baseline_total = 0
        candidate_total = 0
        for flex in range(121):
            baseline = local_collision_pairs(data, skin(data, data.W, flex, twist))
            candidate = local_collision_pairs(
                data, pair_candidate_skin(data, region, result.fractions, flex, twist),
            )
            baseline_total += len(baseline)
            candidate_total += len(candidate)
            rows.append({
                "twist_deg": twist,
                "flex_deg": flex,
                "baseline_pairs": len(baseline),
                "candidate_pairs": len(candidate),
                "candidate_face_pairs": json.dumps(candidate),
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
        "seed": args.seed,
        "evaluations": result.evaluations,
        "region_size": len(region),
        "active_vertices": int(result.active.sum()),
        "training_poses": TRAINING_POSES,
        "training_baseline_pairs": 123,
        "training_candidate_pairs": result.score,
        "training_candidate_counts": result.counts,
        "weight_penalty": result.penalty,
        "max_weight_sum_error": float(np.abs(weights.sum(axis=1) - 1).max()),
        "outside_region_changed_values": int(np.count_nonzero(weights[outside] != data.W[outside])),
        "screening_totals": totals,
        "screening_cases": len(rows),
        "elapsed_seconds": time.perf_counter() - started,
        "scope": "Numeric local-elbow triangle-intersection screen; not full-mesh or human acceptance.",
    }
    (args.output / "report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8",
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
