import os
import unittest
from pathlib import Path

import numpy as np

from repair import (
    candidate_weights,
    load_danica,
    local_collision_pairs,
    optimize_pair,
    skin,
)


CODEX_WORK = Path(os.environ.get("HELLONEKO_DANICA_WORK", "./danica_work"))


class SearchTests(unittest.TestCase):
    def test_seeded_search_is_repeatable_and_never_returns_worse_than_original(self):
        data = load_danica(CODEX_WORK)
        seeds = np.array([
            13764, 13744, 13719, 13793, 13765,
            13763, 13794, 13791, 13766, 13755,
        ])
        from repair import editable_region
        region = editable_region(data.F, data.patch, seeds)
        poses = [(73, 0), (90, 0)]
        baseline = sum(
            len(local_collision_pairs(data, skin(data, data.W, flex, twist)))
            for flex, twist in poses
        )

        first = optimize_pair(data, region, poses, seed=7, iterations=12)
        second = optimize_pair(data, region, poses, seed=7, iterations=12)

        self.assertLessEqual(first.score, baseline)
        np.testing.assert_array_equal(first.fractions, second.fractions)
        self.assertEqual(first.counts, second.counts)
        self.assertTrue(np.all(first.fractions >= 0))
        self.assertTrue(np.all(first.fractions <= 1))
        exported = candidate_weights(data, region, first.fractions)
        np.testing.assert_allclose(exported.sum(axis=1), 1.0, atol=1e-12)


if __name__ == "__main__":
    unittest.main()
