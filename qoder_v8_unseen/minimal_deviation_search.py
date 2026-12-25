import os
import argparse
import json
import time
from pathlib import Path

import numpy as np

from repair import (
    bone_weight,
    candidate_weights,
    deformation_metrics,
    fraction_smoothness,
    load_danica,
    local_collision_pairs,
    pair_candidate_skin,
    quality_regression,
    skin,
)


QUALITY_KEYS = ("area", "compression", "stretch", "angle", "marked")


def training_poses():
    poses = [
        (flex, twist)
        for twist in (-45, 0, 45)
        for flex in (0, 5, 10, 11, 15, 20, 24, 25, 30, 36, 45, 55, 66, 73, 80, 90, 98, 105, 108, 112, 120)
    ]
    poses += [(float(flex), float(twist)) for twist in (-22.5, 22.5) for flex in range(0, 121, 10)]
    poses += [(73, -30), (88.5, -30), (88, 45), (96.25, 22.5), (110, -22.5), (60, 30), (104.5, -22.5)]
    return poses


def run_search(output, work, sweeps=2, random_iterations=240, smoke=False):
    started = time.perf_counter()
    output = Path(output)
    output.mkdir(parents=True, exist_ok=False)
    data = load_danica(Path(work))
    with np.load(Path("results_quality_zero_training") / "candidate.npz") as archive:
        region = archive["region"].copy()
        initial = archive["fractions"].copy()

    pair = bone_weight(data, 129)[region] + bone_weight(data, 133)[region]
    lower = bone_weight(data, 133)[region]
    original = np.divide(lower, pair, out=np.zeros_like(pair), where=pair > 1e-10)
    active = (pair > 1e-10) & (data.I[region] == 129).any(axis=1) & (data.I[region] == 133).any(axis=1)
    poses = training_poses()[:4] if smoke else training_poses()
    bases = []
    references = []
    for flex, twist in poses:
        baseline = skin(data, data.W, flex, twist)
        bases.append(baseline)
        references.append(deformation_metrics(data, baseline))

    def evaluate(fractions):
        fractions = np.clip(np.asarray(fractions, dtype=float), 0, 1)
        fractions[~active] = original[~active]
        score = 0
        structural_cases = 0
        quality = {key: 0.0 for key in QUALITY_KEYS}
        structural_cost = 0.0
        geometry_cost = 0.0
        fold_cost = 0.0
        for (flex, twist), baseline, reference in zip(poses, bases, references):
            vertices = pair_candidate_skin(data, region, fractions, flex, twist)
            current = deformation_metrics(data, vertices)
            regression = quality_regression(reference, current)
            score += len(local_collision_pairs(data, vertices))
            for key in QUALITY_KEYS:
                quality[key] += regression[key]
            structural = (
                regression["area"] / max(reference["min_area"], 0.05)
                + regression["compression"] / max(reference["min_stretch"], 0.05)
                + regression["stretch"] / max(reference["max_stretch"], 1.0)
                + regression["angle"] / 180.0
            )
            structural_cost += structural
            structural_cases += int(any(
                regression[key] > (0.005 if key == "angle" else 1e-6)
                for key in ("area", "compression", "stretch", "angle")
            ))
            displacement = vertices[region] - baseline[region]
            geometry_cost += float(np.mean((displacement * displacement).sum(axis=1)))
            for key in ("angle_p95", "angle_mean", "angle_p90"):
                scale = max(reference[key], 5.0 if key != "angle_mean" else 1.0)
                fold_cost += max(0.0, current[key] - reference[key]) / scale
            fold_cost += max(0, current["sharp_edges"] - reference["sharp_edges"]) * 0.05

        penalty = float(np.mean((pair * (fractions - original)) ** 2))
        smoothness = fraction_smoothness(data, region, fractions)
        hard = (
            score * 1e12
            + structural_cases * 1e9
            + sum(quality.values()) * 1e7
            + structural_cost * 1e6
        )
        objective = hard + penalty * 2e6 + geometry_cost * 2e5 + fold_cost * 200 + smoothness * 1e4
        return {
            "fractions": fractions.copy(),
            "score": score,
            "structural_cases": structural_cases,
            "quality": quality,
            "structural_cost": structural_cost,
            "penalty": penalty,
            "geometry_cost": geometry_cost,
            "fold_cost": fold_cost,
            "smoothness": smoothness,
            "objective": objective,
        }

    best = evaluate(initial)
    start = best
    evaluations = 1
    trace = []

    def write_checkpoint():
        weights = candidate_weights(data, region, best["fractions"])
        np.savez_compressed(
            output / "checkpoint.npz",
            weights=weights,
            region=region,
            fractions=best["fractions"],
            active=active,
            source_sha256=np.array(data.sha256),
        )
        summary = {key: value for key, value in best.items() if key != "fractions"}
        (output / "checkpoint.json").write_text(
            json.dumps({"evaluations": evaluations, "best": summary}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    write_checkpoint()
    for sweep in range(sweeps):
        improved = 0
        for index in np.flatnonzero(active):
            current_value = best["fractions"][index]
            original_value = original[index]
            values = np.unique(np.clip(np.concatenate((
                np.linspace(0, 1, 3 if smoke else 21),
                current_value + np.array([-0.04, 0.04] if smoke else [-0.08, -0.04, -0.02, 0.02, 0.04, 0.08]),
                original_value + (current_value - original_value) * np.array([0.5, 0.75]),
            )), 0, 1))
            for value in values:
                candidate = best["fractions"].copy()
                candidate[index] = value
                result = evaluate(candidate)
                evaluations += 1
                if result["objective"] < best["objective"]:
                    best = result
                    improved += 1
            write_checkpoint()
        print(
            "sweep", sweep, "improved", improved,
            "objective", best["objective"], "penalty", best["penalty"],
            "geometry", best["geometry_cost"], flush=True,
        )
        trace.append({
            "sweep": sweep,
            "improved": improved,
            "penalty": best["penalty"],
            "geometry_cost": best["geometry_cost"],
            "objective": best["objective"],
        })

    rng = np.random.default_rng(20261225)
    for iteration in range(random_iterations):
        candidate = best["fractions"].copy()
        count = min(2, int(active.sum()))
        indices = rng.choice(np.flatnonzero(active), size=count, replace=False)
        scale = 0.025 if iteration < random_iterations / 2 else 0.01
        candidate[indices] += rng.normal(0, scale, len(indices))
        result = evaluate(candidate)
        evaluations += 1
        if result["objective"] < best["objective"]:
            best = result
        if (iteration + 1) % 20 == 0:
            write_checkpoint()
    write_checkpoint()

    weights = candidate_weights(data, region, best["fractions"])
    outside = np.ones(len(weights), dtype=bool)
    outside[region] = False
    assert np.array_equal(weights[outside], data.W[outside])
    assert weights.min() >= 0
    np.savez_compressed(
        output / "candidate.npz",
        weights=weights,
        region=region,
        fractions=best["fractions"],
        active=active,
        training_poses=np.array(poses),
        source_sha256=np.array(data.sha256),
        objective=np.array(best["objective"]),
    )
    changed = [
        (int(vertex), round(float(a), 5), round(float(b), 5))
        for vertex, a, b in zip(region, initial, best["fractions"])
        if abs(a - b) > 1e-12
    ]
    strip = lambda value: {key: item for key, item in value.items() if key != "fractions"}
    report = {
        "label": "minimal_weight_deviation_smoke" if smoke else "minimal_weight_deviation_v8",
        "poses": poses,
        "evaluations": evaluations,
        "elapsed_seconds": time.perf_counter() - started,
        "initial": strip(start),
        "best": strip(best),
        "trace": trace,
        "changed_from_v5": changed,
        "scope": "Candidate search minimizing deviation from original weights and geometry under hard local constraints; requires full independent and visual validation.",
    }
    (output / "probe_report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8",
    )
    return report


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=Path("results_minimal_weight_v8"))
    parser.add_argument("--work", type=Path, default=Path(os.environ.get("HELLONEKO_DANICA_WORK", "./danica_work")))
    parser.add_argument("--sweeps", type=int, default=2)
    parser.add_argument("--random-iterations", type=int, default=240)
    args = parser.parse_args()
    report = run_search(args.output, args.work, sweeps=args.sweeps, random_iterations=args.random_iterations)
    print(json.dumps(report["best"], ensure_ascii=False, indent=2), flush=True)
    print("changed", report["changed_from_v5"], flush=True)


if __name__ == "__main__":
    main()
