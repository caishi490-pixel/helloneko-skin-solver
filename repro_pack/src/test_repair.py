import unittest

import numpy as np

from repair import editable_region, set_pair_fraction


class EditableRegionTests(unittest.TestCase):
    def test_includes_seeds_and_only_direct_edge_neighbors_inside_patch(self):
        faces = np.array([[0, 1, 2], [2, 1, 3], [3, 4, 5]])
        patch = np.array([0, 1, 2, 3, 4])

        region = editable_region(faces, patch, np.array([2]))

        np.testing.assert_array_equal(region, np.array([0, 1, 2, 3]))


class PairFractionTests(unittest.TestCase):
    def test_reallocates_only_the_selected_bone_pair_on_selected_vertices(self):
        weights = np.array([
            [0.6, 0.3, 0.1],
            [0.2, 0.5, 0.3],
            [0.4, 0.4, 0.2],
        ])
        original = weights.copy()

        changed = set_pair_fraction(
            weights, np.array([0, 1]), upper=0, lower=1,
            fractions=np.array([0.25, 1.0]),
        )

        np.testing.assert_allclose(changed[0], [0.675, 0.225, 0.1])
        np.testing.assert_allclose(changed[1], [0.0, 0.7, 0.3])
        np.testing.assert_array_equal(changed[2], original[2])
        np.testing.assert_allclose(changed.sum(axis=1), 1.0)
        self.assertTrue(changed.min() >= 0)
        np.testing.assert_array_equal(weights, original)


if __name__ == "__main__":
    unittest.main()
