import os
import unittest
from pathlib import Path

import numpy as np

from repair import (
    candidate_weights,
    load_danica,
    local_collision_pairs,
    pair_candidate_skin,
    skin,
)


CODEX_WORK = Path(os.environ.get("HELLONEKO_DANICA_WORK", "./danica_work"))


class DanicaIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = load_danica(CODEX_WORK)
        cls.samples = np.load(CODEX_WORK / "samples.npz")

    def test_numeric_skinning_reproduces_blender_original_at_two_twisted_poses(self):
        for sample_index, flex, twist in [(24, 90, 45), (30, 120, 0)]:
            with self.subTest(flex=flex, twist=twist):
                vertices = skin(self.data, self.data.W, flex, twist)
                error = np.linalg.norm(
                    vertices - self.samples["V"][sample_index], axis=1,
                )
                self.assertLess(float(error.max()), 1e-5)

    def test_pair_candidate_matches_explicit_pmx_slot_edits(self):
        region = np.array([13764, 13744, 13719, 13793])
        fractions = np.array([0.2, 0.4, 0.6, 0.8])
        expected_weights = self.data.W.copy()
        for vertex, fraction in zip(region, fractions):
            upper_slot = np.flatnonzero(self.data.I[vertex] == 129)
            lower_slot = np.flatnonzero(self.data.I[vertex] == 133)
            pair_total = (
                expected_weights[vertex, upper_slot].sum()
                + expected_weights[vertex, lower_slot].sum()
            )
            expected_weights[vertex, upper_slot] = pair_total * (1 - fraction)
            expected_weights[vertex, lower_slot] = pair_total * fraction

        expected = skin(self.data, expected_weights, 90, 45)
        actual = pair_candidate_skin(self.data, region, fractions, 90, 45)

        np.testing.assert_allclose(actual, expected, atol=1e-6, rtol=0)
        np.testing.assert_allclose(
            candidate_weights(self.data, region, fractions), expected_weights,
            atol=1e-12, rtol=0,
        )

    def test_collision_screen_reproduces_the_known_72_and_73_degree_onset(self):
        at_72 = local_collision_pairs(self.data, skin(self.data, self.data.W, 72, 0))
        at_73 = local_collision_pairs(self.data, skin(self.data, self.data.W, 73, 0))

        self.assertEqual(at_72, [])
        self.assertEqual(at_73, [
            (16630, 16680),
            (16630, 16681),
            (16681, 16750),
            (16748, 16750),
        ])


if __name__ == "__main__":
    unittest.main()
