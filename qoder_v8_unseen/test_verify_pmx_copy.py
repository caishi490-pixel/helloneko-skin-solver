import unittest

import numpy as np

from verify_pmx_copy import compare_expanded_arrays


def base_inputs():
    oi = np.array([[10, 11, -1, -1], [11, 10, -1, -1], [12, 10, -1, -1]], dtype=int)
    ow = np.array([[0.8, 0.2, 0.0, 0.0], [0.6, 0.4, 0.0, 0.0], [1.0, 0.0, 0.0, 0.0]])
    opos = np.array([[0.0, 0.0, 0.0], [1.0, 2.0, 3.0], [-1.0, 0.5, 2.0]])
    return dict(
        oi=oi,
        ow=ow,
        opos=opos,
        ci=oi.copy(),
        cw=ow.copy(),
        cpos=opos.copy(),
        counts_equal={k: True for k in ("vertices", "faces", "textures", "materials", "bones", "morphs", "display", "rigids", "joints")},
        faces_equal=True,
        full_stream_consumed={"original": True, "candidate": True},
    )


class CompareExpandedArraysTests(unittest.TestCase):
    def test_identical_arrays_pass_with_zero_changed(self):
        r = compare_expanded_arrays(**base_inputs(), scope="unit test")
        self.assertTrue(r["passed"])
        self.assertEqual(r["changed_vertices"], 0)
        self.assertEqual(r["changed_vertex_indices"], [])
        self.assertEqual(r["positions_max_abs_difference"], 0.0)
        self.assertTrue(r["bone_index_columns_equal"])

    def test_in_region_weight_reallocation_passes_and_reports_indices(self):
        kw = base_inputs()
        kw["cw"][0] = [0.5, 0.5, 0.0, 0.0]
        kw["cw"][1] = [0.6, 0.4, 0.0, 0.0]
        r = compare_expanded_arrays(**kw, allowed_changed_vertices=[0, 2], scope="unit test")
        self.assertTrue(r["passed"])
        self.assertEqual(r["changed_vertices"], 1)
        self.assertEqual(r["changed_vertex_indices"], [0])
        self.assertTrue(r["changed_vertices_within_allowed"])
        self.assertAlmostEqual(r["max_weight_difference_vs_original"], 0.3)
        self.assertLess(r["candidate_weight_sum_max_error"], 2e-6)

    def test_changed_vertex_outside_allowed_set_fails(self):
        kw = base_inputs()
        kw["cw"][2] = [0.7, 0.3, 0.0, 0.0]
        r = compare_expanded_arrays(**kw, allowed_changed_vertices=[0, 1], scope="unit test")
        self.assertFalse(r["changed_vertices_within_allowed"])
        self.assertFalse(r["passed"])
        self.assertEqual(r["changed_vertex_indices"], [2])

    def test_weight_sum_error_and_negative_weight_fail(self):
        kw = base_inputs()
        kw["cw"][0] = [0.9, 0.9, 0.0, 0.0]
        r = compare_expanded_arrays(**kw, scope="unit test")
        self.assertFalse(r["candidate_weights_normalized"])
        self.assertFalse(r["passed"])

        kw2 = base_inputs()
        kw2["cw"][0] = [1.1, -0.1, 0.0, 0.0]
        r2 = compare_expanded_arrays(**kw2, scope="unit test")
        self.assertFalse(r2["candidate_weights_non_negative"])
        self.assertFalse(r2["passed"])

    def test_position_bone_index_face_stream_and_count_changes_fail(self):
        for field in ("position", "bone", "face", "stream", "count"):
            kw = base_inputs()
            if field == "position":
                kw["cpos"][1, 0] += 1e-4
            elif field == "bone":
                kw["ci"][0] = [11, 10, -1, -1]
            elif field == "face":
                kw["faces_equal"] = False
            elif field == "stream":
                kw["full_stream_consumed"] = {"original": True, "candidate": False}
            elif field == "count":
                c = dict(kw["counts_equal"])
                c["morphs"] = False
                kw["counts_equal"] = c
            r = compare_expanded_arrays(**kw, scope="unit test")
            self.assertFalse(r["passed"], msg=field)


if __name__ == "__main__":
    unittest.main()
