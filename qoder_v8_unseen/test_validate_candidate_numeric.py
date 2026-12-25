import os
import unittest
from pathlib import Path

import numpy as np

from repair import load_danica
from validate_candidate_numeric import check_weight_integrity, pose_sets


class ValidateCandidateNumericTests(unittest.TestCase):
    def test_pose_sets_have_expected_sizes_and_fresh_random_seed(self):
        sets = pose_sets()
        expected = {
            "integer_363": 363,
            "dense_1205": 1205,
            "independent_offaxis_964": 964,
            "fresh_random_2000_seed_20261227": 2000,
        }
        self.assertEqual(set(sets), set(expected))
        for name, count in expected.items():
            self.assertEqual(len(sets[name]), count, name)
            self.assertEqual(len(set(sets[name])), count, f"{name} has duplicate poses")
        random_poses = sets["fresh_random_2000_seed_20261227"]
        self.assertTrue(all(0 <= flex <= 120 for flex, _ in random_poses))
        self.assertTrue(all(-45 <= twist <= 45 for _, twist in random_poses))

    def test_weight_integrity_rejects_outside_change_and_bad_normalization(self):
        data = load_danica(Path(os.environ.get("HELLONEKO_DANICA_WORK", "./danica_work")))
        with np.load("results_minimal_weight_v8_checkpointed/candidate.npz") as archive:
            region = archive["region"].copy()
            weights = archive["weights"].copy()
        check_weight_integrity(data, weights, region)

        bad = weights.copy()
        outside = np.ones(len(weights), dtype=bool)
        outside[region] = False
        bad[np.flatnonzero(outside)[0], 0] += 0.01
        with self.assertRaises(AssertionError):
            check_weight_integrity(data, bad, region)

        bad_norm = weights.copy()
        bad_norm[region[0], 0] *= 0.5
        with self.assertRaises(AssertionError):
            check_weight_integrity(data, bad_norm, region)


if __name__ == "__main__":
    unittest.main()
