import os
import unittest
from pathlib import Path
from types import SimpleNamespace

import numpy as np

from repair import (
    coordinate_polish_fold,
    coordinate_polish_quality,
    evaluate_pair_quality,
    fold_objective,
    fraction_smoothness,
    load_danica,
    optimize_pair_quality,
    quality_objective,
)


CODEX_WORK = Path(os.environ.get("HELLONEKO_DANICA_WORK", "./danica_work"))
LOCAL_RESULTS = Path(__file__).resolve().parent / "results"


class QualityEvaluationTests(unittest.TestCase):
    def test_fraction_smoothness_counts_internal_and_boundary_edges(self):
        data = SimpleNamespace(
            F=np.array([[0, 1, 2], [0, 2, 3]]),
            I=np.tile([129, 133, -1, -1], (4, 1)),
            W=np.tile([0.5, 0.5, 0.0, 0.0], (4, 1)),
        )
        region = np.array([1, 2])

        constant = fraction_smoothness(data, region, np.array([0.5, 0.5]))
        alternating = fraction_smoothness(data, region, np.array([0.0, 1.0]))

        self.assertEqual(constant, 0.0)
        self.assertAlmostEqual(alternating, 0.4375)

    def test_objective_does_not_trade_structural_regression_for_fewer_warnings(self):
        structural = SimpleNamespace(
            score=0, structural_cases=1, structural_cost=0.01,
            quality={"marked": 0}, smoothness=0.0, penalty=0.0,
        )
        warnings_only = SimpleNamespace(
            score=0, structural_cases=0, structural_cost=0.0,
            quality={"marked": 10}, smoothness=0.0, penalty=0.0,
        )

        self.assertLess(quality_objective(warnings_only), quality_objective(structural))

    def test_coordinate_polish_improves_the_known_regression_without_collision(self):
        data = load_danica(CODEX_WORK)
        with np.load(LOCAL_RESULTS / "candidate.npz") as candidate:
            region = candidate["region"].copy()
            fractions = candidate["fractions"].copy()
        before = evaluate_pair_quality(data, region, [(120, 0)], fractions)

        result = coordinate_polish_quality(
            data, region, [(120, 0)], fractions, sweeps=1, steps=10,
        )

        self.assertEqual(result.score, 0)
        self.assertLess(result.quality_cost, before.quality_cost)
        self.assertEqual(result.evaluations, 1 + int(result.active.sum()) * 11)

    def test_fold_polish_reduces_broad_angle_distribution_cost(self):
        data = load_danica(CODEX_WORK)
        candidate_path = Path(__file__).resolve().parent / "results_quality_zero_training" / "candidate.npz"
        with np.load(candidate_path) as candidate:
            region = candidate["region"].copy()
            fractions = candidate["fractions"].copy()
        before = evaluate_pair_quality(data, region, [(73, -45)], fractions)

        self.assertGreater(before.fold_cost, 0)
        self.assertGreater(before.geometry_cost, 0)
        result = coordinate_polish_fold(
            data, region, [(73, -45)], fractions, sweeps=1, steps=10,
        )

        self.assertEqual(result.score, 0)
        self.assertEqual(result.structural_cases, 0)
        self.assertLess(fold_objective(result), fold_objective(before))
        self.assertEqual(result.evaluations, 1 + int(result.active.sum()) * 11)

    def test_known_zero_collision_candidate_is_penalized_for_120_degree_regression(self):
        data = load_danica(CODEX_WORK)
        with np.load(LOCAL_RESULTS / "candidate.npz") as candidate:
            region = candidate["region"].copy()
            fractions = candidate["fractions"].copy()

        result = evaluate_pair_quality(data, region, [(120, 0)], fractions)

        self.assertEqual(result.score, 0)
        self.assertGreater(result.quality["area"], 0.028)
        self.assertGreater(result.quality["compression"], 0.025)
        self.assertGreater(result.quality["angle"], 3.3)
        self.assertGreater(result.quality_cost, 0.5)

    def test_search_improves_the_seeded_regression_without_restoring_collision(self):
        data = load_danica(CODEX_WORK)
        with np.load(LOCAL_RESULTS / "candidate.npz") as candidate:
            region = candidate["region"].copy()
            fractions = candidate["fractions"].copy()
        before = evaluate_pair_quality(data, region, [(120, 0)], fractions)

        result = optimize_pair_quality(
            data, region, [(120, 0)],
            seed=11, iterations=96, initial_fractions=fractions,
        )

        self.assertEqual(result.score, 0)
        self.assertLess(result.quality_cost, before.quality_cost)
        np.testing.assert_allclose(result.fractions, np.clip(result.fractions, 0, 1))


if __name__ == "__main__":
    unittest.main()
